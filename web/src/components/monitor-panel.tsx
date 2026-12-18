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
/** One model instance from GET /api/v1/instances. The snapshot also carries
 *  the latest terminal instance per model, so residency must be derived
 *  from the lifecycle tag, never from the list length. */
type Instance = {
  id: string
  modelId: string
  lifecycle:
    | { _tag: "Loading"; stage: string; fraction: number }
    | { _tag: "Ready"; allocation: Allocation }
    | { _tag: "Stopping"; reason: string; allocation: { _tag: string; allocation?: Allocation } }
    | { _tag: "Stopped"; reason: string }
    | { _tag: "Failed" }
}
type Allocation = {
  contextWindowTokens: number
  memoryDomains: {
    memoryDomainId: string
    modelBytes: number
    contextBytes: number
    computeBytes: number
    auxiliaryBytes: number
  }[]
  streaming?: {
    experts: number
    slots: number
    tiers: { memoryDomainId: string; bytes: number }[]
    host?: { memoryDomainId: string; slots: number; ceilingSlots: number; bytes: number }
    diskBytes: number
  }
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

const domainTotal = (d: Allocation["memoryDomains"][number]) =>
  d.modelBytes + d.contextBytes + d.computeBytes + d.auxiliaryBytes
/** Host RAM domains are named for the system; device domains for the device. */
const domainKind = (id: string) => (/system|host|ram|cpu/i.test(id) ? "RAM" : "VRAM")

function Residency({ instance }: { instance: Instance }) {
  const life = instance.lifecycle
  const allocation = life._tag === "Ready" ? life.allocation
    : life._tag === "Stopping" ? life.allocation.allocation : undefined
  const state = life._tag === "Loading" ? `Loading ${life.stage} ${Math.round(life.fraction * 100)}%`
    : life._tag === "Stopping" ? `Stopping (${life.reason})` : life._tag
  const s = allocation?.streaming
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2 dark:bg-slate-850">
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate text-sm font-medium">{instance.modelId}</span>
        <span className={`shrink-0 text-xs font-medium ${life._tag === "Ready" ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400"}`}>{state}</span>
      </div>
      {allocation ? (
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm tabular-nums">
          {allocation.memoryDomains.map(d => (
            <span key={d.memoryDomainId}>
              {domainKind(d.memoryDomainId)} <strong>{gib(domainTotal(d))}</strong>
              <span className="text-slate-400"> ({d.memoryDomainId})</span>
            </span>
          ))}
          <span className="text-slate-500">ctx {allocation.contextWindowTokens.toLocaleString()}</span>
        </div>
      ) : <p className="mt-1 text-sm text-slate-500">No memory held yet.</p>}
      {s && (
        <p className="mt-1 text-sm tabular-nums text-slate-600 dark:text-slate-300">
          Experts {s.slots}/{s.experts} slots resident
          {s.tiers.map(t => <span key={t.memoryDomainId}> · {domainKind(t.memoryDomainId)} {gib(t.bytes)}</span>)}
          {s.host && <span> · RAM tier {gib(s.host.bytes)} ({s.host.slots}/{s.host.ceilingSlots} slots)</span>}
          <span> · disk {gib(s.diskBytes)}</span>
        </p>
      )}
    </div>
  )
}

export function MonitorPanel() {
  const [monitor, setMonitor] = useState<Monitor | null>(null)
  const [instances, setInstances] = useState<Instance[] | null>(null)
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
        const list = (i as { instances?: Instance[] } | null)?.instances
        // Terminal instances stay in the snapshot for history; only
        // Loading/Ready/Stopping actually hold memory.
        setInstances(Array.isArray(list)
          ? list.filter(x => x.lifecycle._tag !== "Stopped" && x.lifecycle._tag !== "Failed")
          : null)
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
          <Stat label="Resident instances" value={instances === null ? "—" : String(instances.length)} />
          <Stat label="Requests" value={String(r.total)} />
          <Stat label="Errors (5xx)" value={String(r.errors)} tone={r.errors > 0 ? "text-red-600 dark:text-red-400" : undefined} />
          <Stat label="In flight" value={String(r.inFlight)} />
          <Stat label="Latency avg" value={num(r.avgLatencyMs, " ms")} />
          <Stat label="Latency max" value={num(r.maxLatencyMs, " ms")} />
          <Stat label="Host RAM" value={`${gib(monitor.host.ramUsedBytes)} / ${gib(monitor.host.ramTotalBytes)}`} />
        </div>
      </section>
      <section className="rounded-xl border border-slate-200 p-4 dark:border-slate-750">
        <h3 className="mb-3 text-sm font-semibold">Model residency</h3>
        {instances === null
          ? <p className="text-sm text-slate-500">Instance list unavailable.</p>
          : instances.length === 0
            ? <p className="text-sm text-slate-500">No model resident. Load one and its VRAM/RAM split shows here.</p>
            : <div className="flex flex-col gap-2">{instances.map(x => <Residency key={x.id} instance={x} />)}</div>}
      </section>
      <p className="text-xs text-slate-400">Refreshes every 2 seconds. “—” means the driver or OS did not report it.</p>
    </div>
  )
}
