//! What tha_computer.py writes, cut into lines, and the state they mean. Nothing here depends on the system.

/// The question of `pair`: it has no end of line, so it counts as a line as soon as it is complete.
pub const CODE_PROMPT: &str = "Code on the board: ";

#[derive(Default)]
pub struct Lines(Vec<u8>);

impl Lines {
    pub fn add(&mut self, data: &[u8]) -> Vec<String> {
        self.0.extend_from_slice(data);
        let mut lines = vec![];
        loop {
            if self.0.starts_with(CODE_PROMPT.as_bytes()) {
                self.0.drain(..CODE_PROMPT.len());
                lines.push(CODE_PROMPT.to_string());
            } else if let Some(end) = self.0.iter().position(|b| *b == b'\n') {
                let line: Vec<u8> = self.0.drain(..=end).collect();
                lines.push(String::from_utf8_lossy(&line).trim_end().to_string());
            } else {
                return lines;
            }
        }
    }
}

/// The state of `run`, from its log lines. test_tha_computer.py checks that the program still writes these texts.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Status {
    pub connected: bool,
    pub refused: bool,
    pub permission_missing: bool,
}

impl Status {
    pub fn read(&mut self, line: &str) {
        if line.ends_with(" Connected.") {
            self.connected = true;
            self.refused = false;
        } else if line.contains("Connection closed.") || line.contains("Connection failed: ") {
            self.connected = false;
        } else if line.contains("Pair the computer again.") {
            self.connected = false;
            self.refused = true;
        } else if line.contains("Permission: ") {
            self.permission_missing = line.ends_with("missing");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_cut_between_two_reads_gives_the_same_lines() {
        let text = "Code on the board: Wrong code.\nCode on the board: Paired as Davidé's Mac.\nhalf".as_bytes();
        for cut in 0..=text.len() {
            let mut lines = Lines::default();
            let mut got = lines.add(&text[..cut]);
            got.extend(lines.add(&text[cut..]));
            assert_eq!(
                got,
                [CODE_PROMPT, "Wrong code.", CODE_PROMPT, "Paired as Davidé's Mac."],
                "cut at {cut}"
            );
        }
    }

    #[test]
    fn state_follows_the_log() {
        let mut status = Status::default();
        status.read("2027-01-02 10:00:00 Permission: missing");
        assert!(status.permission_missing && !status.connected);
        status.read("2027-01-02 10:00:01 Connected.");
        assert!(status.connected);
        status.read("2027-01-02 10:00:02 Connection closed.");
        assert!(!status.connected);
        status.read("2027-01-02 10:00:03 The server refused the token. Pair the computer again.");
        status.read("2027-01-02 10:00:04 Connection failed: TimeoutError.");
        assert!(
            status.refused && !status.connected,
            "a failure does not hide the refusal"
        );
        status.read("2027-01-02 10:00:05 Connected.");
        status.read("2027-01-02 10:00:06 Permission: ok");
        assert_eq!(
            status,
            Status {
                connected: true,
                ..Default::default()
            }
        );
    }
}
