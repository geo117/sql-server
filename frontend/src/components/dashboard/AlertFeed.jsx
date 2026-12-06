import {
  FaCircleCheck,
  FaCircleExclamation,
  FaGears,
  FaLinkSlash,
  FaMicrochip,
} from 'react-icons/fa6'

/**
 * Alertas derivadas de la última lectura. No son notificaciones push: son un
 * resumen persistente para que el operador vea qué exige atención antes de
 * empezar a leer tablas.
 */
export default function AlertFeed({
  blockedCount = 0,
  slowCount = 0,
  failedJobs = 0,
  runningJobs = 0,
  cpuPercent = null,
}) {
  const alerts = []

  if (blockedCount > 0) {
    alerts.push({
      tone: 'danger',
      icon: <FaLinkSlash aria-hidden="true" />,
      text: `${blockedCount} ${blockedCount === 1 ? 'bloqueo activo' : 'bloqueos activos'}`,
    })
  }

  if (failedJobs > 0) {
    alerts.push({
      tone: 'warning',
      icon: <FaCircleExclamation aria-hidden="true" />,
      text: `${failedJobs} ${failedJobs === 1 ? 'job fallido' : 'jobs fallidos'} en 24 h`,
    })
  }

  if (slowCount > 0) {
    alerts.push({
      tone: 'warning',
      icon: <FaCircleExclamation aria-hidden="true" />,
      text: `${slowCount} ${slowCount === 1 ? 'consulta lenta' : 'consultas lentas'}`,
    })
  }

  if (cpuPercent !== null && Number(cpuPercent) >= 80) {
    alerts.push({
      tone: 'danger',
      icon: <FaMicrochip aria-hidden="true" />,
      text: `CPU del motor al ${Math.round(Number(cpuPercent))}%`,
    })
  }

  if (runningJobs > 0) {
    alerts.push({
      tone: 'info',
      icon: <FaGears aria-hidden="true" />,
      text: `${runningJobs} ${runningJobs === 1 ? 'job en ejecución' : 'jobs en ejecución'}`,
    })
  }

  if (!alerts.length) {
    alerts.push({
      tone: 'ok',
      icon: <FaCircleCheck aria-hidden="true" />,
      text: 'Sin alertas activas en esta lectura',
    })
  }

  return (
    <div className="alert-strip" role="group" aria-label="Alertas activas">
      <span className="alert-strip__label">Atención</span>
      {alerts.map((alert) => (
        <span key={alert.text} className={`alert-chip alert-chip--${alert.tone}`}>
          {alert.icon}
          {alert.text}
        </span>
      ))}
    </div>
  )
}
