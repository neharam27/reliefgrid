/** Four charts, each one series or one whole, so a single colour or a short fixed palette. */
import { useState, type ReactNode } from 'react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { ErrorState, Loading } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import type { Stats } from '@/lib/api/types'
import { STATUS_LABEL } from '@/lib/domain'
import { useStats } from './queries'

const AXIS = { fontSize: 11, fill: 'var(--text-dim)' }
const hourLabel = (iso: string) =>
  new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    hour12: false,
  }).format(new Date(iso))

/** Statuses folded to six groups, the most a donut can carry. */
export function statusGroups(by: Stats['by_status']) {
  const count = (...names: string[]) =>
    by.filter((b) => names.includes(b.label)).reduce((sum, b) => sum + b.count, 0)
  return [
    { label: 'Needs review', count: count('needs_review') },
    { label: 'Open', count: count('open') },
    { label: 'In progress', count: count('claimed', 'en_route', 'on_site') },
    { label: 'Resolved', count: count('resolved') },
    { label: 'Unreachable', count: count('unreachable') },
    { label: 'Rejected or merged', count: count('rejected', 'merged') },
  ]
}

function Card({
  title,
  note,
  table,
  children,
}: {
  title: string
  note: string
  table: { head: string[]; rows: (string | number)[][] }
  children: ReactNode
}) {
  const [asTable, setAsTable] = useState(false)
  return (
    <section className="glass p-3" aria-label={title}>
      <div className="mb-2 flex items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-medium">{title}</h3>
          <p className="text-xs text-dim">{note}</p>
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => setAsTable((v) => !v)}
          aria-pressed={asTable}
        >
          {asTable ? 'Chart' : 'Table'}
        </Button>
      </div>
      {asTable ? (
        <table className="num w-full text-xs">
          <thead>
            <tr className="text-left text-dim">
              {table.head.map((h) => (
                <th key={h} className="pb-1 font-normal">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => (
              <tr key={String(row[0])} className="border-t border-line">
                {row.map((cell, i) => (
                  <td key={i} className="py-0.5">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        children
      )}
    </section>
  )
}

const Tip = ({
  active,
  payload,
  label,
}: {
  active?: boolean
  payload?: { value: number }[]
  label?: string
}) =>
  active && payload?.length ? (
    <div className="glass num px-2 py-1 text-xs">
      {label}: <strong>{payload[0]?.value}</strong>
    </div>
  ) : null

export function StatsTab() {
  const stats = useStats()
  if (stats.isPending) return <Loading label="Loading statistics" />
  if (stats.isError)
    return <ErrorState message={stats.error.message} onRetry={() => void stats.refetch()} />
  const data = stats.data
  const groups = statusGroups(data.by_status)
  const hourly = data.hourly.map((h) => ({ hour: hourLabel(h.hour), created: h.created }))

  return (
    <div className="h-full space-y-3 overflow-y-auto p-3">
      <Card
        title="Requests per hour"
        note="Last 24 hours, Chennai time"
        table={{ head: ['Hour', 'Requests'], rows: hourly.map((h) => [h.hour, h.created]) }}
      >
        <ResponsiveContainer width="100%" height={150}>
          <AreaChart data={hourly} margin={{ top: 6, right: 6, bottom: 0, left: -24 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis
              dataKey="hour"
              tick={AXIS}
              axisLine={{ stroke: 'var(--axis)' }}
              tickLine={false}
              interval={3}
            />
            <YAxis tick={AXIS} axisLine={false} tickLine={false} allowDecimals={false} />
            <Tooltip content={<Tip />} />
            <Area
              type="monotone"
              dataKey="created"
              stroke="var(--series-1)"
              strokeWidth={2}
              fill="var(--series-1)"
              fillOpacity={0.1}
              dot={false}
              isAnimationActive={false}
              activeDot={{ r: 4, stroke: 'var(--bg-elev)', strokeWidth: 2 }}
            />
          </AreaChart>
        </ResponsiveContainer>
      </Card>

      <Card
        title="Requests by status"
        note="All requests"
        table={{ head: ['Status', 'Requests'], rows: groups.map((g) => [g.label, g.count]) }}
      >
        <div className="flex items-center gap-3">
          <div className="size-[130px] shrink-0">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={groups}
                  dataKey="count"
                  nameKey="label"
                  innerRadius={38}
                  outerRadius={60}
                  stroke="var(--bg-elev)"
                  strokeWidth={2}
                  isAnimationActive={false}
                >
                  {groups.map((g, i) => (
                    <Cell key={g.label} fill={`var(--series-${i + 1})`} />
                  ))}
                </Pie>
                <Tooltip content={<Tip />} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <ul className="flex-1 space-y-1 text-xs">
            {groups.map((g, i) => (
              <li key={g.label} className="flex items-center gap-2">
                <span
                  aria-hidden
                  className="size-2.5 rounded-sm"
                  style={{ background: `var(--series-${i + 1})` }}
                />
                <span className="flex-1">{g.label}</span>
                <span className="num">{g.count}</span>
              </li>
            ))}
          </ul>
        </div>
      </Card>

      <Card
        title="Time to claim"
        note="How long requests wait for a volunteer"
        table={{
          head: ['Wait', 'Requests'],
          rows: data.time_to_claim.map((b) => [b.label, b.count]),
        }}
      >
        <ResponsiveContainer width="100%" height={140}>
          <BarChart data={data.time_to_claim} margin={{ top: 14, right: 6, bottom: 0, left: -24 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis
              dataKey="label"
              tick={AXIS}
              axisLine={{ stroke: 'var(--axis)' }}
              tickLine={false}
            />
            <YAxis tick={AXIS} axisLine={false} tickLine={false} allowDecimals={false} />
            <Tooltip content={<Tip />} cursor={{ fill: 'var(--grid)' }} />
            <Bar
              dataKey="count"
              fill="var(--series-1)"
              radius={[4, 4, 0, 0]}
              maxBarSize={24}
              isAnimationActive={false}
            >
              <LabelList dataKey="count" position="top" style={AXIS} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Card>

      <Card
        title="Waiting by area"
        note="Needs review or open, the busiest areas"
        table={{
          head: ['Area', 'Waiting', 'All'],
          rows: data.by_area.map((a) => [a.area, a.waiting, a.total]),
        }}
      >
        <ResponsiveContainer width="100%" height={Math.max(90, data.by_area.length * 26 + 10)}>
          <BarChart
            data={data.by_area}
            layout="vertical"
            margin={{ top: 0, right: 28, bottom: 0, left: 0 }}
          >
            <XAxis type="number" hide />
            <YAxis
              type="category"
              dataKey="area"
              width={92}
              tick={AXIS}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip content={<Tip />} cursor={{ fill: 'var(--grid)' }} />
            <Bar
              dataKey="waiting"
              fill="var(--series-1)"
              radius={[0, 4, 4, 0]}
              barSize={14}
              isAnimationActive={false}
            >
              <LabelList dataKey="waiting" position="right" style={AXIS} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Card>
      <p className="text-xs text-dim">
        {Object.keys(STATUS_LABEL).length} request states, shown in {groups.length} groups.
      </p>
    </div>
  )
}
