import UIKit
import WebKit

/// 整个 App 只有一个页面：全屏 WKWebView 载入包内的 index.html。
/// 页面自己处理安全区与返回逻辑，原生层只负责补齐安卓端有、iOS 端缺的能力：
/// 1. 从包内提供资源（wolfjudge://）
/// 2. 提供一个同步可读的 Key-Value 存储（复用了页面里的 AndroidStore 接口名）
/// 3. 键盘弹出时收缩 WebView 视口（对齐安卓 manifest 的 windowSoftInputMode=adjustResize）
/// 4. exitApp 落地（安卓 finish() 的等价行为）
/// 5. 关掉双击 / 双指缩放（对齐安卓 setSupportZoom(false)）
/// 6. 关掉回弹、长按菜单这些 iOS 上多余的交互
final class WebViewController: UIViewController {

    private var webView: WKWebView!
    private var handlers: [MessageProxy] = []
    private var keyboardObservers: [NSObjectProtocol] = []
    private var themeObservers: [NSObjectProtocol] = []

    /// 页面当前是不是深色；决定状态栏文字颜色与窗口底色
    private var themeIsDark = false

    override var preferredStatusBarStyle: UIStatusBarStyle {
        if themeIsDark { return .lightContent }
        if #available(iOS 13.0, *) { return .darkContent }
        return .default
    }

    /// 跟随页面主题刷新原生外观（页面切浅色/深色时由 LocalStore 通知）
    private func applyChrome(dark: Bool) {
        themeIsDark = dark
        view.backgroundColor = dark
            ? UIColor(red: 0x13 / 255.0, green: 0x13 / 255.0, blue: 0x13 / 255.0, alpha: 1)
            : .systemBackground
        setNeedsStatusBarAppearanceUpdate()
    }

    /// 键盘遮住的高度（points）。页面是 position:fixed 铺满，收缩 WebView 的 frame
    /// 就会让所有 .screen 跟着缩，内部滚动容器自动可滚 —— 等价于安卓的 adjustResize。
    private var keyboardOverlap: CGFloat = 0

    // MARK: - 生命周期

    override func viewDidLoad() {
        super.viewDidLoad()
        applyChrome(dark: LocalStore.shared.snapshot["wj_theme"] == "dark")
        setupWebView()
        loadPage()
        observeKeyboard()
        observeTheme()
    }

    deinit {
        keyboardObservers.forEach { NotificationCenter.default.removeObserver($0) }
        themeObservers.forEach { NotificationCenter.default.removeObserver($0) }
    }

    /// 页面在「设置 → 界面设置」里换主题时，同步状态栏与窗口底色
    private func observeTheme() {
        let token = NotificationCenter.default.addObserver(
            forName: .wjThemeChanged, object: nil, queue: .main
        ) { [weak self] note in
            guard let self = self else { return }
            self.applyChrome(dark: (note.object as? String) == "dark")
        }
        themeObservers.append(token)
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        guard let webView = webView else { return }
        let height = max(0, view.bounds.height - keyboardOverlap)
        let target = CGRect(x: 0, y: 0, width: view.bounds.width, height: height)
        if webView.frame != target {
            webView.frame = target
        }
    }

    override var preferredStatusBarStyle: UIStatusBarStyle { .darkContent }
    override var prefersStatusBarHidden: Bool { false }
    override var prefersHomeIndicatorAutoHidden: Bool { false }
    override var supportedInterfaceOrientations: UIInterfaceOrientationMask { .allButUpsideDown }

    // MARK: - 构建 WebView

    private func setupWebView() {
        let configuration = WKWebViewConfiguration()
        configuration.allowsInlineMediaPlayback = true
        configuration.mediaTypesRequiringUserActionForPlayback = []
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true

        let webRoot = Bundle.main.url(forResource: "web", withExtension: nil)
            ?? Bundle.main.bundleURL
        configuration.setURLSchemeHandler(BundleSchemeHandler(root: webRoot),
                                          forURLScheme: BundleSchemeHandler.scheme)

        let bootstrap = Self.bootstrapScript()
        let controller = WKUserContentController()
        controller.addUserScript(WKUserScript(source: bootstrap,
                                              injectionTime: .atDocumentStart,
                                              forMainFrameOnly: true))

        let storeProxy = MessageProxy()
        storeProxy.onMessage = { body in
            guard let dict = body as? [String: Any] else { return }
            let key = dict["k"] as? String ?? ""
            let value = dict["v"] as? String
            LocalStore.shared.set(key, value)
        }
        controller.add(storeProxy, name: "wolfStore")
        handlers.append(storeProxy)

        let lifeProxy = MessageProxy()
        lifeProxy.onMessage = { [weak self] body in
            guard let action = body as? String else { return }
            switch action {
            case "ready":
                self?.pageDidBecomeReady()
            case "exit":
                self?.leaveApp()
            default:
                break
            }
        }
        controller.add(lifeProxy, name: "wolfLife")
        handlers.append(lifeProxy)

        configuration.userContentController = controller

        let webView = WKWebView(frame: view.bounds, configuration: configuration)
        webView.autoresizingMask = [.flexibleWidth]
        webView.isOpaque = false
        webView.backgroundColor = .clear
        webView.scrollView.backgroundColor = .clear
        webView.scrollView.bounces = false
        webView.scrollView.alwaysBounceVertical = false
        webView.scrollView.alwaysBounceHorizontal = false
        webView.scrollView.showsVerticalScrollIndicator = false
        webView.scrollView.showsHorizontalScrollIndicator = false
        // 页面自己用 env(safe-area-inset-*)，所以不要自动内缩，否则会叠加两遍
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        webView.allowsBackForwardNavigationGestures = false
        webView.navigationDelegate = self
        webView.uiDelegate = self
        // 对齐安卓 setTextZoom(100)：字号只由页面内设置控制，不跟随系统字号
        webView.pageZoom = 1.0
        #if DEBUG
        if #available(iOS 16.4, *) { webView.isInspectable = true }
        #endif

        lockZoom(webView)

        view.addSubview(webView)
        self.webView = webView
    }

    private func loadPage() {
        var components = URLComponents()
        components.scheme = BundleSchemeHandler.scheme
        components.host = BundleSchemeHandler.host
        components.path = "/" + BundleSchemeHandler.rootIndex
        guard let url = components.url else { return }
        webView.load(URLRequest(url: url))
    }

    // MARK: - 缩放锁（安卓 setSupportZoom(false) / setBuiltInZoomControls(false)）

    /// WKWebView 的捏合手势是懒创建的，didFinish 之后再锁一次最稳
    private func lockZoom(_ webView: WKWebView) {
        webView.scrollView.minimumZoomScale = 1
        webView.scrollView.maximumZoomScale = 1
        webView.scrollView.zoomScale = 1
        webView.scrollView.pinchGestureRecognizer?.isEnabled = false
    }

    // MARK: - 键盘（安卓 windowSoftInputMode=adjustResize）

    private func observeKeyboard() {
        let center = NotificationCenter.default
        keyboardObservers.append(center.addObserver(forName: UIResponder.keyboardWillChangeFrameNotification,
                                                    object: nil, queue: .main) { [weak self] note in
            self?.applyKeyboard(note)
        })
        keyboardObservers.append(center.addObserver(forName: UIResponder.keyboardWillHideNotification,
                                                    object: nil, queue: .main) { [weak self] note in
            self?.applyKeyboard(note, hidden: true)
        })
    }

    private func applyKeyboard(_ note: Notification, hidden: Bool = false) {
        var overlap: CGFloat = 0
        if !hidden,
           let frame = (note.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? NSValue)?.cgRectValue {
            let inView = view.convert(frame, from: nil)
            overlap = max(0, view.bounds.maxY - inView.minY)
        }
        if abs(overlap - keyboardOverlap) < 0.5 { return }
        keyboardOverlap = overlap
        let duration = (note.userInfo?[UIResponder.keyboardAnimationDurationUserInfoKey] as? Double) ?? 0.25
        view.setNeedsLayout()
        UIView.animate(withDuration: duration, delay: 0,
                       options: [.beginFromCurrentState, .curveEaseOut]) {
            self.view.layoutIfNeeded()
        }
        if overlap > 0 { scrollFocusedFieldIntoView(after: duration) }
    }

    /// 视口收缩后，当前输入框可能仍落在折叠线以下，主动把它滚到中间
    private func scrollFocusedFieldIntoView(after delay: Double) {
        let script = """
        (function(){
          var el = document.activeElement;
          if (!el || el === document.body || !el.scrollIntoView) return;
          el.scrollIntoView({ block: 'center', inline: 'nearest' });
        })();
        """
        DispatchQueue.main.asyncAfter(deadline: .now() + delay + 0.05) { [weak self] in
            self?.webView.evaluateJavaScript(script, completionHandler: nil)
        }
    }

    // MARK: - 退出（安卓 finish() 的等价行为）

    /// iOS 不允许 App 自己 exit()，这里把 App 挂起回桌面：
    /// 对用户来说与「退出」一致，从多任务回来还能接着上一局。
    private func leaveApp() {
        DispatchQueue.main.async {
            let selector = NSSelectorFromString("suspend")
            if UIApplication.shared.responds(to: selector) {
                _ = UIApplication.shared.perform(selector)
            }
        }
    }

    private func pageDidBecomeReady() {
        // 首帧已渲染完，可用于埋点 / 关闭启动占位图
    }

    // MARK: - 注入存储桥

    /// 把 UserDefaults 里的数据在 document start 前塞成同步对象。
    /// 页面里原本为 Android 写的 `AndroidStore.get/set/ready/exitApp`
    /// 在这里原样实现（名字保留，避免两个平台走不同代码路径）。
    private static func bootstrapScript() -> String {
        let snapshot = LocalStore.shared.snapshot
        var json = "{}"
        if let data = try? JSONSerialization.data(withJSONObject: snapshot, options: []),
           let text = String(data: data, encoding: .utf8) {
            json = text
                .replacingOccurrences(of: "\u{2028}", with: "\\u2028")
                .replacingOccurrences(of: "\u{2029}", with: "\\u2029")
        }

        return """
        (function(){
          var map = \(json);
          function has(o, k){ return Object.prototype.hasOwnProperty.call(o, k); }
          function post(name, payload){
            try { window.webkit.messageHandlers[name].postMessage(payload); } catch (e) {}
          }
          window.AndroidStore = {
            get: function(k){
              k = String(k);
              return has(map, k) ? map[k] : null;
            },
            set: function(k, v){
              k = String(k);
              var empty = (v === null || v === undefined || v === '');
              if (empty) { delete map[k]; } else { map[k] = String(v); }
              post('wolfStore', { k: k, v: empty ? null : String(v) });
            },
            ready: function(){ post('wolfLife', 'ready'); },
            exitApp: function(){ post('wolfLife', 'exit'); }
          };
          // 双指缩放兜底：viewport 已声明 user-scalable=no，这里再拦一道手势
          document.addEventListener('gesturestart', function(e){
            if (e.cancelable) e.preventDefault();
          }, { passive: false });
        })();
        """
    }
}

// MARK: - 导航策略

extension WebViewController: WKNavigationDelegate {

    func webView(_ webView: WKWebView,
                 decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }

        let scheme = url.scheme?.lowercased() ?? ""
        let internalSchemes: Set<String> = [BundleSchemeHandler.scheme, "about", "blob", "data", "file"]
        if internalSchemes.contains(scheme) {
            decisionHandler(.allow)
            return
        }

        // 站外链接（http / https / tel / mailto）交给系统，别把 WebView 导走
        if ["http", "https", "mailto", "tel"].contains(scheme) {
            UIApplication.shared.open(url, options: [:], completionHandler: nil)
        }
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        lockZoom(webView)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        // 系统内存吃紧会杀 Web 进程，静默重载回到首页
        webView.reload()
    }
}

// MARK: - JS 弹窗（页面目前不用，兜底避免静默失败）

extension WebViewController: WKUIDelegate {

    func webView(_ webView: WKWebView,
                 runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "好", style: .default) { _ in completionHandler() })
        present(alert, animated: true, completion: nil)
    }

    func webView(_ webView: WKWebView,
                 runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "取消", style: .cancel) { _ in completionHandler(false) })
        alert.addAction(UIAlertAction(title: "确定", style: .default) { _ in completionHandler(true) })
        present(alert, animated: true, completion: nil)
    }
}

// MARK: - 消息桥（弱引用，避免 WebView ↔ 控制器循环持有）

final class MessageProxy: NSObject, WKScriptMessageHandler {

    var onMessage: ((Any) -> Void)?

    func userContentController(_ userContentController: WKUserContentController,
                               didReceive message: WKScriptMessage) {
        onMessage?(message.body)
    }
}
