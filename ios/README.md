# iOS 版（IPA）构建与安装说明

## 先说结论

iOS 的安装包 **必须在 macOS + Xcode 上编译**（生成 arm64 机器码），签名可以后补——**全能签只能签名，不能编译**，它需要一个已经编译好的 `.ipa` 当输入。这台 Windows 机器没有 macOS / Xcode / iOS SDK，所以产不出那个 `.ipa`。做法是：**工程已经写好且能直接编译**，用免费的 GitHub macOS 机器编译一次，拿到 `.ipa` 丢进全能签即可。

> ⚠️ 路线 A 是 PWA，**不产出 `.ipa`**，它只是把网页装到主屏幕（没有 .app 包体，全能签也无从下手）。要文件就必须走 B 或 C。

| 路线 | 需要什么 | 耗时 | 结果 |
|---|---|---|---|
| A. PWA 装到主屏幕 | 一个 https 网址（GitHub Pages / 任意静态托管） | 2 分钟 | 全屏、离线可用，但**没有 ipa 文件** |
| B. 有 Mac | Xcode 15+ | 10 分钟 | 真机直接跑；或 Archive 出 `.ipa` |
| C. 没 Mac，用云端 | GitHub 账号（免费） | 15 分钟 | 云端编译出 `.ipa`，**全能签直接签名安装**，全程不用电脑也能操作 |

> 全能签用的是你自己的证书，有效期取决于证书本身（7 天 / 1 年 / 企业签），到期重签同一个 ipa 即可，App 内数据不会丢。

---

## 路线 A：不签名，先装到主屏幕

网页版和 App 是同一份代码（`index.html`），已经内置 `manifest.webmanifest` 与 `sw.js`，满足 PWA 安装条件。

1. 把这几个文件放到任意支持 https 的静态托管（GitHub Pages、Cloudflare Pages、Vercel 都行）：`index.html`、`manifest.webmanifest`、`sw.js`、`icons/` 整个目录。
2. iPhone 用 **Safari** 打开该网址 → 底部分享按钮 → **添加到主屏幕**。
3. 从桌面图标启动：全屏无地址栏、断网也能用、数据存在本机。

注意：`file://` 直接打开 html 是装不了的，PWA 必须走 https。

---

## 路线 B：有 Mac

```bash
cd ios
bash sync_web.sh          # 把根目录最新网页同步进 WolfJudge/web
open WolfJudge.xcodeproj
```

1. Xcode 里选中 **WolfJudge** target → *Signing & Capabilities* → 勾 *Automatically manage signing* → 选你的 Apple ID（个人免费账号即可）。
2. Bundle Identifier 改成别人没用过的，例如 `com.ziyi.wolfjudge`（默认就是这个，冲突时加后缀）。
3. 手机插上 → 顶部选你的 iPhone → `⌘R` 运行。首次要在 设置 → 通用 → VPN与设备管理 里信任你的开发者证书。
4. 要 `.ipa`：`Product → Archive` → 在 Organizer 里 `Distribute App → Development` 导出。

命令行出包（免签名，用于给 Sideloadly 重签）：

```bash
xcodebuild -project WolfJudge.xcodeproj -scheme WolfJudge \
  -configuration Release -sdk iphoneos \
  -archivePath build/WolfJudge.xcarchive \
  CODE_SIGNING_ALLOWED=NO archive
```

---

## 路线 C：没 Mac，用 GitHub Actions + 全能签（推荐给你）

仓库里的 `.github/workflows/ios-unsigned-ipa.yml` 会在 GitHub 的 macOS 机器上编译，产出**未签名**的 `.ipa`——全能签正好需要这种输入。

### 1. 把项目推上去（本机执行一次）

```bash
git init
git add .
git commit -m "wolf judge: android + ios"
git branch -M main
git remote add origin https://github.com/<你的账号>/wolf-judge.git
git push -u origin main
```

仓库选 **Public** 最省事（iPad 上不用登录就能下 ipa）；Private 也行，iPad 上先登录 GitHub。

### 2. 云端编译

仓库 → **Actions** → 左侧 *Build iOS IPA (unsigned)* → 右侧 `Run workflow` → 等 4~6 分钟。

### 3. 拿 ipa

跑完有两种拿法，**推荐第二种**：

- 运行页面底部工件 `WolfJudge-unsigned-ipa`——是 zip，要解压一次才得到 ipa。
- 仓库 **Releases** 里已经挂好 `WolfJudge-unsigned.ipa`——iPad 浏览器点一下直接下载，不用解压。

### 4. 全能签安装（iPad 上操作，不需要电脑）

1. iPad 用 Safari 打开那个 Release 链接 → 下载 `WolfJudge-unsigned.ipa` → 落到「文件」App 的下载目录。
2. 打开 **全能签** → 导入 IPA（选「从文件导入」挑刚才的文件；全能签支持直链的话，也可以直接粘 Release 资源地址）。
3. 选择你的签名证书 → 开始签名 → 安装 → 桌面出现图标。
4. 首次启动若提示「未受信任的开发者」，去 设置 → 通用 → VPN与设备管理 里信任对应证书。

> 签名有效期取决于你的证书；过期后用**同一个 ipa** 重签一次即可。App 里的对局历史存在 UserDefaults，重签覆盖安装不会丢。

### 如果 workflow 报错

把 Actions 里 `Archive（关闭签名）` 那一步的日志贴给我，我按行改。

**已经踩过的坑（`runs-on` 别乱改）**：

| 标签 | 现象 |
|---|---|
| `macos-14` | 镜像已下线，任务一启动就 `cancelled`，日志为空、没有 runner 接手 |
| `macos-latest` | 当前指向 macOS 26 镜像，本仓库排队满 15 分钟后被取消 |
| `macos-15` ✅ | 秒级分配，Xcode 16.4 / macOS 15.8，整个 archive 约 70 秒 |

判断方法：新建一个极小 workflow（`on: [workflow_dispatch]` + `run: sw_vers && xcodebuild -version`）单独跑，比反复跑真工程快。

---

## 与安卓版（APK）的功能对齐

两端跑的是**同一份 `index.html`**，所以玩法、词库、版型配置、历史复盘天然一致（构建时各自拷一份，`md5` 相同）。差异只在原生外壳，1.1 版已逐条补齐：

| 能力 | 安卓实现 | iOS 实现（1.1） |
|---|---|---|
| 页面资源 | `assets/index.html` | `web/`（folder reference，整目录进包） |
| 持久化 | `SharedPreferences` + `AndroidStore` 同步接口 | `UserDefaults` + 同名桥（document start 注入快照） |
| 键盘顶起页面 | `windowSoftInputMode="adjustResize"` | 监听键盘 frame，收缩 WKWebView 的 frame（页面是 `position:fixed` 铺满，收缩即等价） |
| 输入框聚焦 | `setTextZoom(100)`，不缩放 | `.ios .finput` 抬到 16px + `pageZoom = 1.0`，规避 iOS「字号<16px 自动放大且不缩回」 |
| 缩放 | `setSupportZoom(false)`、关内置缩放控件 | `pinchGestureRecognizer` 关闭、`min/maxZoomScale = 1`、拦 `gesturestart` |
| 回弹 | `setOverScrollMode(NEVER)` | `scrollView.bounces = false` |
| 退出应用 | `finish()` | 挂起回桌面（iOS 不允许自杀式退出，从多任务回来还能接着上一局） |
| 返回上一级 | 物理返回键 → `window.appBack()` | iOS 无硬件返回键，页面每屏都有「返回」按钮（同一套 `appBack` 逻辑） |

> 只有一处无法完全等价：安卓的物理返回键。iOS 端靠页面内的「返回」按钮，行为链完全一样（设置面板 → 版型设置 → 配置 → 版型列表 → 对局 → 复盘 → 首页）。

---

## 工程结构

```
ios/
├── WolfJudge.xcodeproj/          # 手写工程，含共享 Scheme（xcodebuild 可直接用）
├── WolfJudge/
│   ├── AppDelegate.swift         # 窗口 + 根控制器
│   ├── WebViewController.swift   # 全屏 WKWebView、注入存储桥、导航策略
│   ├── BundleSchemeHandler.swift # wolfjudge:// 从包内读资源
│   ├── LocalStore.swift          # UserDefaults 键值存储
│   ├── Info.plist                # 浅色模式、竖横屏、启动屏白色
│   ├── Assets.xcassets/          # AppIcon 全套 + 启动底色
│   └── web/                      # ← sync_web.sh 生成的网页副本（folder reference，整目录进包）
├── tools/gen_icons.py            # 纯 Python 生成图标（无第三方依赖）
├── sync_web.sh                   # 同步网页资源
└── project.yml                   # XcodeGen 备用描述
```

### 几个刻意的设计

- **不用 `file://` 加载页面**，改自定义 scheme `wolfjudge://local/index.html`。`file://` 下 WKWebView 的 localStorage 不稳、origin 特殊；换 scheme 后行为跟 http 一致。
- **存储走原生桥**。页面里本来就有 `AndroidStore.get/set/ready/exitApp` 接口（为安卓写的），iOS 侧用同名实现注入（`WKUserScript` 在 document start 写入快照，写操作异步回传 UserDefaults）。所以两个平台是同一段页面代码，设置、历史记录都能持久化。
- **不额外做安全区内缩**（`contentInsetAdjustmentBehavior = .never`），页面自己用 `env(safe-area-inset-*)` 排版，否则会内缩两遍。
- **关闭惯性回弹、缩放手势和滚动条**，避免 iOS 上那种“整页橡皮筋”的廉价感。

### 改了网页之后

只改根目录 `index.html` 即可，然后：

```bash
bash ios/sync_web.sh     # iOS
bash build_apk.sh        # Android（脚本里已自动拷贝）
```

### 换图标

改 `ios/tools/gen_icons.py` 里的 `HEAD/EYES/NOSE` 控制点，然后 `python ios/tools/gen_icons.py` —— 会同时重刷 iOS 全套尺寸和 PWA 图标。

---

## 验证情况

已做：

- **云端真编译过**：GitHub `macos-15`（Xcode 16.4）`archive` 成功，Swift 无编译错误，产出 ipa 里 Mach-O 为 arm64、`web/index.html` 与本地 `md5` 一致。
- **WebKit 引擎回归**（iOS 的同一个内核，iPad 视口 820×1180）：首页三个入口、版型配置 → 版型设置改名/加词、开始游戏、方块拖入玩家卡与信息栏、设置滑块，全部正常，无 JS 报错。
- `project.pbxproj` / `xcscheme` 结构自检：括号配平、对象 ID 全部有定义且被引用、Scheme 的 BlueprintIdentifier 与 target 一致。
- AppIcon 18 个尺寸齐全（iPhone 8 档 + iPad 5 档 + 1024 营销图），PNG 为 RGB 无 alpha（App Store 硬性要求）。

**仍未验证**：键盘收缩视口、`exitApp` 挂起、捏合锁这三项是原生行为，只能在真机上观察（本机无 macOS / iOS 模拟器）。装好后如果哪一项不对，把你看到的现象告我，我按行改。
