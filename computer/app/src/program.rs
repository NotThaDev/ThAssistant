//! One run of tha_computer.py, with the Python inside the app.

use std::io::{Read, Write, pipe};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;

use tauri::{AppHandle, Manager};

use crate::status::Lines;

pub struct Program {
    child: Arc<Mutex<Child>>,
    input: ChildStdin, // kept open: with --with-parent the program ends when it closes
}

impl Program {
    /// `on_line` gets the output and errors, `on_exit` comes after the last line. Both are called from another thread.
    pub fn start(
        app: &AppHandle,
        arguments: &[&str],
        mut on_line: impl FnMut(String) + Send + 'static,
        on_exit: impl FnOnce(bool) + Send + 'static,
    ) -> Result<Self, Box<dyn std::error::Error>> {
        let resources = app.path().resource_dir()?;
        let (mut output, writer) = pipe()?;
        let mut child = Command::new(resources.join("python/bin/python3.13"))
            .args(["-I", "-B", "-u"]) // -B: a cache written inside the app would break its signature
            .arg(resources.join("tha_computer.py"))
            .args(arguments)
            .stdin(Stdio::piped())
            .stdout(writer.try_clone()?)
            .stderr(writer)
            .spawn()?;
        let input = child.stdin.take().expect("stdin is piped");
        let child = Arc::new(Mutex::new(child));
        let same = child.clone();
        thread::spawn(move || {
            let (mut lines, mut data) = (Lines::default(), [0; 4096]);
            while let Ok(n @ 1..) = output.read(&mut data) {
                lines.add(&data[..n]).into_iter().for_each(&mut on_line);
            }
            let ok = same.lock().unwrap().wait().is_ok_and(|status| status.success());
            on_exit(ok);
        });
        Ok(Self { child, input })
    }

    pub fn send(&mut self, line: &str) {
        let _ = writeln!(self.input, "{line}"); // an error means that it has ended: on_exit tells
    }

    pub fn stop(&self) {
        let _ = self.child.lock().unwrap().kill();
    }
}
