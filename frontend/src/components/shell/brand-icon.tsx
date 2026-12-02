import { Box, Factory, Wrench, Zap, Truck, FlaskConical, Stethoscope, Warehouse, type LucideIcon } from 'lucide-react'

// Small allow-list keyed by domain.yaml `branding.icon`; avoids bundling every lucide icon.
const ICONS: Record<string, LucideIcon> = {
  factory: Factory,
  wrench: Wrench,
  zap: Zap,
  truck: Truck,
  flask: FlaskConical,
  stethoscope: Stethoscope,
  warehouse: Warehouse,
}

export function BrandIcon({ name, className }: { name?: string; className?: string }) {
  const Icon = (name && ICONS[name.toLowerCase()]) || Box
  return <Icon className={className} aria-hidden="true" />
}
