// Native macOS Radio Arcade companion: AppKit + WebKit, no Python or Qt.
// The only permitted origin is the existing Ragtime localhost web controller.
import AppKit
import WebKit

func approvedURL(_ raw: String) -> URL? {
    guard raw.count < 2048, !raw.unicodeScalars.contains(where: { $0.value < 32 || $0 == "\\" }),
          let url = URL(string: raw),
          let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
          parts.scheme == "http", parts.user == nil, parts.password == nil,
          parts.fragment == nil, let port = parts.port, port > 0,
          ["127.0.0.1", "localhost", "::1"].contains(parts.host ?? "") else {
        return nil
    }
    return url
}

final class ArcadeApp: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    let origin: URL
    var window: NSWindow?
    var view: WKWebView?

    init(origin: URL) { self.origin = origin }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        let menu = NSMenu()
        let applicationMenu = NSMenu()
        applicationMenu.addItem(withTitle: "Quit Radio Arcade", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let menuItem = NSMenuItem()
        menuItem.submenu = applicationMenu
        menu.addItem(menuItem)
        NSApp.mainMenu = menu

        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: CGRect(x: 0, y: 0, width: 1120, height: 760), configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        view = web
        let win = NSWindow(contentRect: CGRect(x: 80, y: 80, width: 1120, height: 760),
                           styleMask: [.titled, .closable, .miniaturizable, .resizable],
                           backing: .buffered, defer: false)
        win.title = "Radio Arcade · Full Game Window"
        win.contentView = web
        win.minSize = NSSize(width: 480, height: 380)
        win.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        window = win
        web.load(URLRequest(url: origin))
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let target = navigationAction.request.url,
              target.scheme == origin.scheme && target.host == origin.host && target.port == origin.port else {
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        return nil
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

let args = CommandLine.arguments
let index = args.firstIndex(of: "--url")
guard let i = index, i + 1 < args.count, let url = approvedURL(args[i + 1]) else {
    fputs("Radio Arcade needs a valid local game URL.\n", stderr)
    exit(2)
}
let app = NSApplication.shared
let delegate = ArcadeApp(origin: url)
app.delegate = delegate
app.run()
