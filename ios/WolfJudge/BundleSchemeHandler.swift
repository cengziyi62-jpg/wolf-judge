import Foundation
import WebKit

/// 用自定义 scheme（wolfjudge://local/…）从 App 包内读页面，而不是 file://。
///
/// 原因：WKWebView 对 file:// 的 origin 处理很别扭（localStorage 不稳定、
/// 相对路径受限）。换成自定义 scheme 后 origin 固定，配合原生存储桥，
/// 冷启动后设置与历史记录都能保住。
final class BundleSchemeHandler: NSObject, WKURLSchemeHandler {

    static let scheme = "wolfjudge"
    static let host = "local"
    static let rootIndex = "index.html"

    private let root: URL

    private static let mimeTypes: [String: String] = [
        "html": "text/html", "htm": "text/html",
        "js": "text/javascript", "mjs": "text/javascript",
        "css": "text/css", "json": "application/json",
        "webmanifest": "application/manifest+json",
        "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
        "gif": "image/gif", "svg": "image/svg+xml", "webp": "image/webp",
        "ico": "image/x-icon", "txt": "text/plain",
        "woff": "font/woff", "woff2": "font/woff2", "ttf": "font/ttf", "otf": "font/otf"
    ]

    init(root: URL) {
        self.root = root
    }

    func webView(_ webView: WKWebView, start urlSchemeTask: WKURLSchemeTask) {
        guard let url = urlSchemeTask.request.url else { return }

        var relative = url.path
        if relative.isEmpty || relative == "/" { relative = "/" + Self.rootIndex }

        let decoded = relative.removingPercentEncoding ?? relative
        let parts = decoded.split(separator: "/").filter { !$0.isEmpty && $0 != "." }
        guard !parts.contains("..") else {
            Self.fail(urlSchemeTask, code: 403)
            return
        }

        let fileURL = parts.reduce(root) { $0.appendingPathComponent(String($1)) }
        guard FileManager.default.fileExists(atPath: fileURL.path),
              let data = try? Data(contentsOf: fileURL) else {
            Self.fail(urlSchemeTask, code: 404)
            return
        }

        let ext = fileURL.pathExtension.lowercased()
        let mime = Self.mimeTypes[ext] ?? "application/octet-stream"
        let isText = mime.hasPrefix("text/") || mime.contains("json") || mime.contains("javascript")
        let response = URLResponse(url: url,
                                   mimeType: mime,
                                   expectedContentLength: data.count,
                                   textEncodingName: isText ? "utf-8" : nil)
        urlSchemeTask.didReceive(response)
        urlSchemeTask.didReceive(data)
        urlSchemeTask.didFinish()
    }

    func webView(_ webView: WKWebView, stop urlSchemeTask: WKURLSchemeTask) {
        // 读取是同步的，没有需要中断的工作
    }

    private static func fail(_ task: WKURLSchemeTask, code: Int) {
        let error = NSError(domain: "WolfJudge.Scheme", code: code, userInfo: [
            NSLocalizedDescriptionKey: code == 404 ? "Not Found" : "Forbidden"
        ])
        task.didFailWithError(error)
    }
}
