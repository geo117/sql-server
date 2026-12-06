/**
 * Marca de la aplicación: una traza de señal sobre la superficie del motor.
 * Se dibuja como SVG para que herede el tamaño y no dependa de fuentes.
 */
export default function BrandMark({ size = 26 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="brandTrace" x1="8" y1="38" x2="56" y2="26" gradientUnits="userSpaceOnUse">
          <stop stopColor="#38BDF8" />
          <stop offset="1" stopColor="#2563EB" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="14" fill="#0F172A" />
      <rect x="1.25" y="1.25" width="61.5" height="61.5" rx="12.75" stroke="#2A3A52" strokeWidth="2.5" />
      <path
        d="M8 39h12l4-13 7 24 5-16 4 5h16"
        stroke="url(#brandTrace)"
        strokeWidth="4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path d="M8 52h48" stroke="#2A3A52" strokeWidth="2" strokeLinecap="round" strokeDasharray="2 6" />
      <circle cx="52" cy="39" r="3" fill="#10B981" />
    </svg>
  )
}
