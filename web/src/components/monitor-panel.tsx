import { useEffect, useState } from "react"

/** Live monitor: polls GET /api/v1/monitor and /api/v1/instances every 2s.
 *  Missing readings show as —, never as invented zeros. */
type Gpu = {
  index: number
  name: string
  temperatureC: number | null
  powerW: number | null
  powerLimitW: number | null
  memoryUsedBytes: number | null
  memoryTotalBytes: number | null
  utilizationPercent: number | null
}
type Monitor = {
  gpus: Gpu[]
  gpuProbeError: string | null
  host: { ramUsedBytes: number | null; ramTotalBytes: number | null }
  requests: {
    total: number
    errors: number
    inFlight: number
    avgLatencyMs: number | null
    maxLatencyMs: number | null
  }
}

const gib = (bytes: number | null) =>
  bytes === null ? "—" : `${(bytes / 1024 ** 3).toFixed(1)} GiB`
const num = (value: number | null, unit: string) =>
  value === null ? "—" : `${value.toFixed(0)}${unit}`

/** Status colour for a temperature: calm, warm, hot. */
const tempTone = (c: number | null) =>
  c === null ? "text-slate-400" : c >= 85 ? "text-red-600 dark:text-red-400"
    : c >= 70 ? "text-amber-600 dark:text-amber-400" : "text-emerald-600 dark:text-emerald-400"

function Bar({ fraction }: { fraction: number | null }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-750">
      <div
        className="h-full rounded-full bg-blue-500 transition-all duration-500"
        style={{ width: `${Math.min(100, Math.max(0, (fraction ?? 0) * 100))}%` }}
      />
    </div>
  )
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2 dark:bg-slate-850">
      <div className="text-[11px] font-medium tracking-wide text-slate-500 uppercase">{label}</div>
      <div className={`text-base font-semibold tabular-nums ${tone ?? ""}`}>{value}</div>
    </div>
  )
}

export function MonitorPanel() {
  const [monitor, setMonitor] = useState<Monitor | null>(null)
  const [instances, setInstances] = useState<string>("—")
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    const poll = async () => {
      try {
        const [m, i] = await Promise.all([
          fetch("/api/v1/monitor").then(r => (r.ok ? r.json() : Promise.reject(new Error(`monitor ${r.status}`)))),
          fetch("/api/v1/instances").then(r => (r.ok ? r.json() : null)).catch(() => null),
        ])
        if (!alive) return
        setMonitor(m as Monitor)
        setError(null)
        const list = (i as { instances?: unknown[] } | null)?.instances
        setInstances(Array.isArray(list) ? String(list.length) : "—")
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : "monitor unavailable")
      }
    }
    void poll()
    const timer = setInterval(() => void poll(), 2000)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [])

  if (error && !monitor)
    return (
      <div className="rounded-lg border border-dashed border-slate-300 px-4 py-6 text-center dark:border-slate-700">
        <p className="text-sm font-medium">Monitor unavailable</p>
        <p className="mt-1 text-sm text-slate-500">{error}. It will keep retrying every 2 seconds.</p>
      </div>
    )
  if (!monitor) return <p className="py-6 text-center text-sm text-slate-500">Reading monitor…</p>

  const r = monitor.requests
  return (
    <div className="flex flex-col gap-4">
      {monitor.gpus.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 px-4 py-6 text-center dark:border-slate-700">
          <p className="text-sm font-medium">No GPU readings</p>
          <p className="mt-1 text-sm text-slate-500">
            {monitor.gpuProbeError ?? "The driver reported no GPUs."} Request and host readings below still work.
          </p>
        </div>
      ) : monitor.gpus.map(gpu => (
        <section key={gpu.index} className="rounded-xl border border-slate-200 p-4 dark:border-slate-750">
          <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <span className={`inline-block size-2 rounded-full ${gpu.temperatureC !== null && gpu.temperatureC >= 85 ? "bg-red-500" : "bg-emerald-500"}`} />
            {gpu.name}
          </h3>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Stat label="Temperature" value={num(gpu.temperatureC, " °C")} tone={tempTone(gpu.temperatureC)} />
            <Stat label="Power" value={`${num(gpu.powerW, " W")} / ${num(gpu.powerLimitW, " W")}`} />
            <Stat label="Utilization" value={num(gpu.utilizationPercent, " %")} />
            <Stat label="VRAM" value={`${gib(gpu.memoryUsedBytes)} / ${gib(gpu.memoryTotalBytes)}`} />
          </div>
          <div className="mt-3">
            <Bar fraction={gpu.memoryUsedBytes !== null && gpu.memoryTotalBytes
              ? gpu.memoryUsedBytes / gpu.memoryTotalBytes : null} />
          </div>
        </section>
      ))}
      <section className="rounded-xl border border-slate-200 p-4 dark:border-slate-750">
        <h3 className="mb-3 text-sm font-semibold">Service</h3>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Stat label="Resident instances" value={instances} />
          <Stat label="Requests" value={String(r.total)} />
          <Stat label="Errors (5xx)" value={String(r.errors)} tone={r.errors > 0 ? "text-red-600 dark:text-red-400" : undefined} />
          <Stat label="In flight" value={String(r.inFlight)} />
          <Stat label="Latency avg" value={num(r.avgLatencyMs, " ms")} />
          <Stat label="Latency max" value={num(r.maxLatencyMs, " ms")} />
          <Stat label="Host RAM" value={`${gib(monitor.host.ramUsedBytes)} / ${gib(monitor.host.ramTotalBytes)}`} />
        </div>
      </section>
      <p className="text-xs text-slate-400">Refreshes every 2 seconds. “—” means the driver or OS did not report it.</p>
    </div>
  )
}
