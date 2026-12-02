// TODO(stub): temporary token smoke page. Delete when the real screens replace it.

const surfaces = [
  { name: 'base', cls: 'bg-base' },
  { name: 'panel', cls: 'bg-panel' },
  { name: 'raised', cls: 'bg-raised' },
  { name: 'well', cls: 'bg-well' },
] as const

const inks = [
  { name: 'text', cls: 'text-ink' },
  { name: 'text-2', cls: 'text-ink-2' },
  { name: 'muted', cls: 'text-ink-muted' },
  { name: 'accent', cls: 'text-agent' },
  { name: 'danger', cls: 'text-danger' },
  { name: 'warn', cls: 'text-warn' },
  { name: 'info', cls: 'text-info' },
  { name: 'success', cls: 'text-success' },
] as const

const swatches = [
  { name: 'border', cls: 'bg-edge', hex: '#363C41' },
  { name: 'control', cls: 'bg-control', hex: '#6A747B' },
  { name: 'accent', cls: 'bg-agent', hex: '#B4E34E' },
  { name: 'accent-wash', cls: 'bg-agent-wash', hex: '12%' },
  { name: 'danger', cls: 'bg-danger', hex: '#F7786E' },
  { name: 'warn', cls: 'bg-warn', hex: '#F2A33A' },
  { name: 'info', cls: 'bg-info', hex: '#6AAEE8' },
  { name: 'success', cls: 'bg-success', hex: '#4CC790' },
  { name: 'c1', cls: 'bg-c1', hex: '#4A94DB' },
  { name: 'c2', cls: 'bg-c2', hex: '#B39A37' },
  { name: 'c3', cls: 'bg-c3', hex: '#BA5DB3' },
  { name: 'c4', cls: 'bg-c4', hex: '#32B08D' },
  { name: 'c5', cls: 'bg-c5', hex: '#7C63D6' },
  { name: 'c6', cls: 'bg-c6', hex: '#42ABC2' },
] as const

const scale = [
  { cls: 'text-kpi reading', label: 'kpi 34/36 wdth 78', sample: '97.4%' },
  { cls: 'text-title-lg', label: 'title-lg 20/26', sample: 'Line 3 overview' },
  { cls: 'text-title', label: 'title 15/20', sample: 'Open incidents' },
  { cls: 'text-body', label: 'body 14/21', sample: 'Capper torque drifted after the 02:10 changeover.' },
  { cls: 'text-data', label: 'data 13/18', sample: 'Fill level low, filler 2' },
  { cls: 'text-caption', label: 'caption 12/16', sample: '14:32:08 updated' },
  { cls: 'text-mono font-mono', label: 'mono 12.5/16', sample: 'CAP-301  INC-1057  S2' },
] as const

const radii = [
  { name: 'chip 2', cls: 'rounded-chip' },
  { name: 'control 4', cls: 'rounded-control' },
  { name: 'panel 6', cls: 'rounded-panel' },
  { name: 'dialog 8', cls: 'rounded-dialog' },
] as const

export default function TokenSmoke() {
  return (
    <main className="mx-auto flex max-w-5xl flex-col gap-4 p-4 xl:p-6">
      <header>
        <h1 className="text-title-lg text-ink">Design tokens</h1>
        <p className="text-caption text-ink-muted">Temporary smoke page for DESIGN section 2.</p>
      </header>

      <section className="rounded-panel border border-edge bg-panel p-4">
        <h2 className="mb-3 text-title text-ink">Ink on surface</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {surfaces.map((s) => (
            <div key={s.name} className={`${s.cls} rounded-control border border-edge p-3`}>
              <p className="mb-1 text-caption text-ink-muted">{s.name}</p>
              <ul className="grid grid-cols-2 gap-x-3 text-data">
                {inks.map((i) => (
                  <li key={i.name} className={i.cls}>
                    {i.name}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-panel border border-edge bg-panel p-4">
        <h2 className="mb-3 text-title text-ink">Swatches</h2>
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {swatches.map((s) => (
            <li key={s.name} className="flex items-center gap-2">
              <span className={`${s.cls} size-8 shrink-0 rounded-control border border-edge`} />
              <span className="text-data text-ink-2">
                {s.name}
                <span className="block font-mono text-mono text-ink-muted">{s.hex}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section className="rounded-panel border border-edge bg-panel p-4">
        <h2 className="mb-3 text-title text-ink">Type scale</h2>
        <dl className="flex flex-col gap-3">
          {scale.map((t) => (
            <div key={t.label} className="grid gap-1 sm:grid-cols-[11rem_1fr] sm:items-baseline">
              <dt className="text-caption text-ink-muted">{t.label}</dt>
              <dd className={`${t.cls} text-ink`}>{t.sample}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-panel border border-edge bg-panel p-4">
          <h2 className="mb-3 text-title text-ink">Radius</h2>
          <ul className="flex flex-wrap gap-3">
            {radii.map((r) => (
              <li key={r.name} className={`${r.cls} border border-control bg-raised px-3 py-2 text-caption text-ink-2`}>
                {r.name}
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded-panel border border-edge bg-panel p-4">
          <h2 className="mb-3 text-title text-ink">Elevation, well, primary</h2>
          <div className="flex flex-wrap items-center gap-3">
            <div className="rounded-control border border-edge bg-raised px-3 py-2 text-caption text-ink-2 shadow-float">
              float
            </div>
            <div className="rounded-panel bg-well px-3 py-2 text-caption text-ink-2 shadow-well">well</div>
            <button
              type="button"
              className="rounded-control bg-agent px-3 py-2 text-data font-medium text-on-agent transition-colors duration-(--duration-state) ease-state hover:brightness-110"
            >
              Primary
            </button>
          </div>
        </div>
      </section>
    </main>
  )
}
