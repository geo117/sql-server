import { useEffect, useRef, useState } from 'react'

/**
 * Lectura de una métrica del motor.
 *
 * Es una celda de instrumento, no una tarjeta decorativa: icono, etiqueta,
 * valor y una línea de contexto. El valor destella cuando cambia para que el
 * operador perciba la actualización sin tener que mirar el reloj.
 */
export default function StatCard({
  label,
  value,
  unit,
  icon,
  tone = 'primary',
  hint,
  pulse = false,
  meter = null,
}) {
  const [flash, setFlash] = useState(false)
  const previous = useRef(value)

  useEffect(() => {
    if (previous.current !== value) {
      previous.current = value
      setFlash(true)
      const id = window.setTimeout(() => setFlash(false), 700)
      return () => window.clearTimeout(id)
    }
    return undefined
  }, [value])

  const classes = ['stat-card']
  if (pulse) classes.push('stat-card--alert')
  if (flash) classes.push('flash')

  return (
    <article className={classes.join(' ')} data-tone={tone}>
      <span className="stat-card__icon" aria-hidden="true">
        {icon}
      </span>

      <div className="stat-card__body">
        <span className="stat-card__label">{label}</span>
        {hint ? <span className="stat-card__hint">{hint}</span> : null}
      </div>

      <span className="stat-card__value">
        {value}
        {unit ? <span className="stat-card__unit">{unit}</span> : null}
      </span>

      {meter !== null ? (
        <span
          className="stat-card__meter"
          role="meter"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(meter * 100)}
          aria-label={label}
        >
          <span style={{ width: `${Math.round(Math.min(Math.max(meter, 0), 1) * 100)}%` }} />
        </span>
      ) : null}
    </article>
  )
}
