import Foundation

/// 页面键值存储的落盘层：写 UserDefaults，冷启动读回。
/// 键名加前缀，避免和系统 / 其它模块撞车。
final class LocalStore {

    static let shared = LocalStore()

    private let defaults = UserDefaults.standard
    private let prefix = "wj.kv."
    private let queue = DispatchQueue(label: "com.ziyi.wolfjudge.store")
    private var cache: [String: String]

    private init() {
        var seeded: [String: String] = [:]
        for (key, value) in defaults.dictionaryRepresentation() where key.hasPrefix(prefix) {
            if let text = value as? String {
                seeded[String(key.dropFirst(prefix.count))] = text
            }
        }
        cache = seeded
    }

    /// 启动时注入给页面的一份快照
    var snapshot: [String: String] {
        queue.sync { cache }
    }

    /// 空串 / nil 视为删除，与网页端 `del()` 的语义一致
    func set(_ key: String, _ value: String?) {
        guard !key.isEmpty else { return }
        queue.sync {
            if let value = value, !value.isEmpty {
                cache[key] = value
                defaults.set(value, forKey: prefix + key)
            } else if cache.removeValue(forKey: key) != nil {
                defaults.removeObject(forKey: prefix + key)
            }
        }
        // 页面切换浅色 / 深色后，通知原生层同步状态栏与窗口底色
        if key == "wj_theme" {
            let dark = (value == "dark")
            DispatchQueue.main.async {
                NotificationCenter.default.post(name: .wjThemeChanged,
                                                object: dark ? "dark" : "light")
            }
        }
    }
}

extension Notification.Name {
    /// 页面主题变化（object 为 "dark" / "light"）
    static let wjThemeChanged = Notification.Name("wjThemeChanged")
}
