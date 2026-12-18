//! Live readings for `GET /api/v1/monitor`: GPU temperature, power, memory
//! and utilization via the driver's own `nvidia-smi` (no new dependency,
//! works on Windows and Linux), host RAM where the OS exposes it cheaply.
//! A failed probe reports its reason; values are never invented. Readings
//! are cached for one second so UI polling cannot spawn a process storm.

use std::sync::Mutex;
use std::time::{Duration, Instant};

use futures_util::future::BoxFuture;
use magnitude_service_contracts::{MonitorGpu, MonitorHost, MonitorProvider};

const CACHE_TTL: Duration = Duration::from_secs(1);
const QUERY: &str = "--query-gpu=index,name,temperature.gpu,power.draw,power.limit,\
                     memory.used,memory.total,utilization.gpu";

type Readings = (Vec<MonitorGpu>, Option<String>, MonitorHost);

#[derive(Default)]
pub struct SystemMonitor {
    cache: Mutex<Option<(Instant, Readings)>>,
}

impl MonitorProvider for SystemMonitor {
    fn readings(&self) -> BoxFuture<'_, Readings> {
        Box::pin(async move {
            if let Ok(cache) = self.cache.lock()
                && let Some((at, readings)) = &*cache
                && at.elapsed() < CACHE_TTL
            {
                return readings.clone();
            }
            let readings = probe();
            if let Ok(mut cache) = self.cache.lock() {
                *cache = Some((Instant::now(), readings.clone()));
            }
            readings
        })
    }
}

fn probe() -> Readings {
    let host = host_ram();
    match std::process::Command::new("nvidia-smi")
        .args([QUERY, "--format=csv,noheader,nounits"])
        .output()
    {
        Ok(output) if output.status.success() => {
            let text = String::from_utf8_lossy(&output.stdout);
            let gpus: Vec<MonitorGpu> = text.lines().filter_map(parse_gpu_line).collect();
            if gpus.is_empty() {
                (gpus, Some("nvidia-smi reported no GPUs".to_owned()), host)
            } else {
                (gpus, None, host)
            }
        }
        Ok(output) => (
            Vec::new(),
            Some(format!(
                "nvidia-smi exited with {}: {}",
                output.status,
                String::from_utf8_lossy(&output.stderr).trim()
            )),
            host,
        ),
        Err(error) => (
            Vec::new(),
            Some(format!("nvidia-smi unavailable: {error}")),
            host,
        ),
    }
}

/// One CSV line: index, name, temp C, power W, limit W, used MiB, total MiB,
/// utilization %. `[N/A]` fields become `None`.
fn parse_gpu_line(line: &str) -> Option<MonitorGpu> {
    let fields: Vec<&str> = line.split(',').map(str::trim).collect();
    if fields.len() != 8 {
        return None;
    }
    let num = |i: usize| fields[i].parse::<f64>().ok();
    let mib = |i: usize| num(i).map(|v| (v * 1024.0 * 1024.0) as u64);
    Some(MonitorGpu {
        index: fields[0].parse().ok()?,
        name: fields[1].to_owned(),
        temperature_c: num(2),
        power_w: num(3),
        power_limit_w: num(4),
        memory_used_bytes: mib(5),
        memory_total_bytes: mib(6),
        utilization_percent: num(7),
    })
}

#[cfg(target_os = "linux")]
fn host_ram() -> MonitorHost {
    let mut total = None;
    let mut available = None;
    if let Ok(meminfo) = std::fs::read_to_string("/proc/meminfo") {
        for line in meminfo.lines() {
            let mut parts = line.split_whitespace();
            match (parts.next(), parts.next()) {
                (Some("MemTotal:"), Some(v)) => total = v.parse::<u64>().ok().map(|kb| kb * 1024),
                (Some("MemAvailable:"), Some(v)) => {
                    available = v.parse::<u64>().ok().map(|kb| kb * 1024)
                }
                _ => {}
            }
        }
    }
    MonitorHost {
        ram_used_bytes: total.zip(available).map(|(t, a)| t.saturating_sub(a)),
        ram_total_bytes: total,
    }
}

#[cfg(not(target_os = "linux"))]
fn host_ram() -> MonitorHost {
    // Windows/macOS host RAM already appears in the hardware snapshot; the
    // monitor does not duplicate it with a second OS call.
    MonitorHost {
        ram_used_bytes: None,
        ram_total_bytes: None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_nvidia_smi_line_and_na_fields() {
        let gpu = parse_gpu_line("0, NVIDIA GeForce RTX 3090 Ti, 35, 16.5, 450, 1024, 24564, 3")
            .expect("line parses");
        assert_eq!(gpu.temperature_c, Some(35.0));
        assert_eq!(gpu.memory_total_bytes, Some(24564 * 1024 * 1024));
        let na = parse_gpu_line("0, GPU, [N/A], [N/A], [N/A], 0, 24564, 0").expect("na parses");
        assert_eq!(na.temperature_c, None);
        assert!(parse_gpu_line("garbage").is_none());
    }
}
