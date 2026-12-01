import UIKit
import WebKit

/// 整个 App 只有一个页面：全屏 WKWebView 载入包内的 index.html。
/// 页面自己处理安全区、滚动与返回逻辑，原生层只负责：
/// 1. 从包内提供资源（wolfjudge://）
/// 2. 提供一个同步可读的 Key-Value 存储（复用了页面里的 AndroidStore 接口名）
/// 3. 关掉回弹 / 缩放 / 长按菜单这些 iOS 上多余的交互
final class WebViewController: UIViewController {

    private var webView: WKWebView!
    private var handlers: [MessageProxy] = []

    // MARK: - 生命周期

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .white
        setupWebView()
        loadPage()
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

        let controller = WKUserContentController()
        controller.addUserScript(WKUserScript(source: Self.bootstrapScript(),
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
        lifeProxy.onMessage = { body in
            if let action = body as? String, action == "ready" {
                // 页面首帧已渲染完，可用于埋点 / 关闭启动占位图
            }
        }
        controller.add(lifeProxy, name: "wolfLife")
        handlers.append(lifeProxy)

        configuration.userContentController = controller

        let webView = WKWebView(frame: view.bounds, configuration: configuration)
        webView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        webView.isOpaque = false
        webView.backgroundColor = .white
        webView.scrollView.backgroundColor = .white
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
        #if DEBUG
        if #available(iOS 16.4, *) { webView.isInspectable = true }
        #endif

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
