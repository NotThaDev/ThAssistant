// swiftc Status.swift test_status.swift -o test_status && ./test_status
import Foundation

func check(_ ok: Bool, _ what: String) {
    if !ok {
        print("FAILED: \(what)")
        exit(1)
    }
}

@main
struct Test {
    static func main() {
        // The question arrives without an end of line, and every cut between two reads gives the same lines.
        let text = "Code on the board: Wrong code.\nCode on the board: Paired as Davidé's Mac.\nhalf"
        let expected = ["Code on the board: ", "Wrong code.", "Code on the board: ", "Paired as Davidé's Mac."]
        let bytes = Data(text.utf8)
        for cut in 0...bytes.count {
            var lines = Lines()
            let got = lines.add(bytes[..<cut]) + lines.add(bytes[cut...])
            check(got == expected, "cut at \(cut): \(got)")
        }

        var status = Status()
        status.read("2027-01-02 10:00:00 Permission: missing")
        check(status == Status(permissionMissing: true), "permission missing")
        status.read("2027-01-02 10:00:01 Connected.")
        check(status.connected, "connected")
        status.read("2027-01-02 10:00:02 Connection closed.")
        check(!status.connected, "closed")
        status.read("2027-01-02 10:00:03 The server refused the token. Pair the computer again.")
        check(status.refused, "refused")
        status.read("2027-01-02 10:00:04 Connection failed: TimeoutError.")
        check(status.refused && !status.connected, "a failure does not hide the refusal")
        status.read("2027-01-02 10:00:05 Connected.")
        status.read("2027-01-02 10:00:06 Permission: ok")
        check(status == Status(connected: true), "all good again")
        print("status: ok")
    }
}
