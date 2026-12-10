import AppKit

// Store-only fixture for Magnet mode: protocol, adoption, toggle, foreign version, Rust-written state.
func check(_ ok: Bool, _ what: String) { if !ok { print("FAIL \(what)"); exit(1) } }
let directory = FileManager.default.temporaryDirectory
    .appendingPathComponent("tg-magnet-\(UUID().uuidString)/Window Magnet", isDirectory: true)
let store = FamilyMagnetStore(directory: directory)
let first = NSRect(x: 10, y: 40, width: 1360, height: 780), second = NSRect(x: 900, y: 40, width: 1000, height: 700)
let empty = try store.read()
check(empty.enabled && empty.frame == nil && empty.revision == 0, "default state")
check(try store.join(at: first, hasPeers: false).frame?.rect == first, "first app publishes")
let adopted = try store.join(at: second, hasPeers: true)
check(adopted.frame?.rect == first && adopted.revision == 1, "later app adopts")
check(try store.publish(second).frame?.rect == second, "publish follows the move")
let off = try store.toggle(using: second)
check(!off.enabled && off.frame == nil, "toggle off clears the frame")
check(try store.publish(first).frame == nil, "disabled publishes nothing")
check(try store.toggle(using: first).frame?.rect == first, "toggle on restores")
let url = directory.appendingPathComponent("state.json")
let raw = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any]
check(raw?["version"] as? Int == 1, "protocol version")
try Data(#"{"version":2,"revision":1,"enabled":true}"#.utf8).write(to: url)
var refused = false
do { _ = try store.read() } catch { refused = true }
check(refused, "foreign version refused")
try Data(#"{"version":1,"revision":7,"enabled":true,"frame":{"x":-500,"y":24,"width":1358,"height":664}}"#.utf8).write(to: url)
check(try store.read().frame?.rect == NSRect(x: -500, y: 24, width: 1358, height: 664), "Rust-written state readable")
print("OK")
