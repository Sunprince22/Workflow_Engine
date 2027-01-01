//! Stopping a command together with everything it started.
//!
//! Killing only the command is not enough: programs it started would carry on without it.

use std::io;
use std::process::{Child, Command};

#[cfg(unix)]
pub struct Tree {
    group: i32,
}

#[cfg(unix)]
impl Tree {
    /// Start the command in a process group of its own.
    pub fn start(command: &mut Command) -> io::Result<(Child, Self)> {
        use std::os::unix::process::CommandExt;
        let child = command.process_group(0).spawn()?;
        let group = child.id() as i32;
        Ok((child, Self { group }))
    }

    pub fn kill(&self) {
        // SAFETY: kill only sends a signal. A negative number means the whole group, and the group is one we made.
        unsafe { libc::kill(-self.group, libc::SIGKILL) };
    }
}

#[cfg(windows)]
pub struct Tree {
    job: std::os::windows::io::RawHandle,
}

#[cfg(windows)]
impl Tree {
    /// Start the command inside a Windows "job". Windows ends everything in the job when the job is closed,
    /// even if this program is the one that crashes.
    pub fn start(command: &mut Command) -> io::Result<(Child, Self)> {
        use std::os::windows::io::AsRawHandle;

        // SAFETY: both pointers may be null, which means default settings and no name.
        let job = unsafe { windows::CreateJobObjectW(std::ptr::null(), std::ptr::null()) };
        if job.is_null() {
            return Err(io::Error::last_os_error());
        }
        let tree = Self { job };
        let mut limits = windows::ExtendedLimits::default();
        limits.basic.flags = windows::KILL_ON_JOB_CLOSE;
        // SAFETY: the pointer and the size describe `limits`, which lives until the call returns.
        if unsafe { windows::SetInformationJobObject(job, windows::EXTENDED_LIMITS, (&raw const limits).cast(), size_of_val(&limits) as u32) } == 0 {
            return Err(io::Error::last_os_error());
        }
        let mut child = command.spawn()?;
        // The command runs for a moment before it joins the job. Anything it starts in that moment would be missed.
        // SAFETY: both handles are open and belong to us.
        if unsafe { windows::AssignProcessToJobObject(job, child.as_raw_handle()) } == 0 {
            let problem = io::Error::last_os_error();
            if child.try_wait()?.is_none() {
                let _ = child.kill();
                let _ = child.wait();
                return Err(problem);
            } // otherwise it had already finished, which is fine
        }
        Ok((child, tree))
    }

    pub fn kill(&self) {
        // SAFETY: the handle stays open until this value is dropped.
        unsafe { windows::TerminateJobObject(self.job, 1) };
    }
}

#[cfg(windows)]
impl Drop for Tree {
    fn drop(&mut self) {
        // SAFETY: we opened this handle and nobody uses it after this.
        unsafe { windows::CloseHandle(self.job) };
    }
}

/// The five Windows functions we need, written out as Microsoft describes them.
#[cfg(windows)]
mod windows {
    use std::ffi::c_void;
    use std::os::windows::io::RawHandle;

    pub const EXTENDED_LIMITS: i32 = 9;
    pub const KILL_ON_JOB_CLOSE: u32 = 0x2000;

    /// JOBOBJECT_BASIC_LIMIT_INFORMATION
    #[repr(C)]
    #[derive(Default)]
    pub struct BasicLimits {
        process_time: i64,
        job_time: i64,
        pub flags: u32,
        smallest_memory: usize,
        largest_memory: usize,
        most_processes: u32,
        affinity: usize,
        priority: u32,
        scheduling: u32,
    }

    /// JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    #[repr(C)]
    #[derive(Default)]
    pub struct ExtendedLimits {
        pub basic: BasicLimits,
        io_counters: [u64; 6],
        memory: [usize; 4],
    }

    #[cfg(target_pointer_width = "64")]
    const _: () = assert!(size_of::<ExtendedLimits>() == 144, "this must match the size Windows expects");

    #[link(name = "kernel32")]
    extern "system" {
        pub fn CreateJobObjectW(security: *const c_void, name: *const u16) -> RawHandle;
        pub fn SetInformationJobObject(job: RawHandle, kind: i32, information: *const c_void, size: u32) -> i32;
        pub fn AssignProcessToJobObject(job: RawHandle, process: RawHandle) -> i32;
        pub fn TerminateJobObject(job: RawHandle, exit_code: u32) -> i32;
        pub fn CloseHandle(handle: RawHandle) -> i32;
    }
}
