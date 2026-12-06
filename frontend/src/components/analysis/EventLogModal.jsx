import Button from 'react-bootstrap/Button'
import Modal from 'react-bootstrap/Modal'
import { FaClock, FaLinkSlash, FaTriangleExclamation, FaXmark } from 'react-icons/fa6'

import { formatDateTimeFull, formatMs, formatNumber } from '../../utils/format'
import { Pill } from '../common/Pill'

/**
 * Modal con las lecturas de la ventana que contienen bloqueos o lentitudes.
 * Cada fila conserva la hora, el proceso foco y el script para poder
 * correlacionar el evento con la gráfica sin salir de la vista.
 */
export default function EventLogModal({
  show,
  onHide,
  kind = 'blocking',
  events = [],
  windowMinutes = 0,
}) {
  const isBlocking = kind === 'blocking'
  const title = isBlocking ? 'Lecturas con bloqueo' : 'Lecturas con lentitud'
  const Icon = isBlocking ? FaLinkSlash : FaTriangleExclamation
  const ordered = [...events].sort((a, b) => b.t - a.t)

  return (
    <Modal
      show={show}
      onHide={onHide}
      size="lg"
      centered
      scrollable
      aria-labelledby="event-log-title"
    >
      <Modal.Header closeButton>
        <div>
          <Modal.Title id="event-log-title" className="d-flex align-items-center gap-2">
            <Icon
              aria-hidden="true"
              style={{ color: isBlocking ? 'var(--danger)' : 'var(--warning)' }}
            />
            {title}
          </Modal.Title>
          <p className="panel__subtitle" style={{ marginTop: 4 }}>
            {ordered.length}{' '}
            {ordered.length === 1 ? 'lectura de inicio' : 'lecturas de inicio'} de la ventana
            {windowMinutes > 0 ? ` · ${Math.round(windowMinutes)} min` : ''}
          </p>
        </div>
      </Modal.Header>

      <Modal.Body>
        {ordered.length === 0 ? (
          <div className="event-log__empty">
            <FaClock aria-hidden="true" />
            <p>
              No hay lecturas con {isBlocking ? 'bloqueo' : 'lentitud'} en la ventana
              actual. La gráfica se actualizará con la próxima lectura.
            </p>
          </div>
        ) : (
          <div className="event-log">
            {ordered.map((event) => {
              const focus = event.focus ?? null
              return (
                <article className="event-log__item" key={event.t}>
                  <header className="event-log__head">
                    <time dateTime={new Date(event.t).toISOString()}>
                      {formatDateTimeFull(event.t)}
                    </time>
                    <Pill tone={isBlocking ? 'danger' : 'warning'}>
                      {isBlocking ? 'Bloqueo' : 'Lentitud'}
                    </Pill>
                  </header>

                  <dl className="event-log__meta">
                    <div>
                      <dt>Usuario</dt>
                      <dd>{focus?.user || '—'}</dd>
                    </div>
                    <div>
                      <dt>SPID</dt>
                      <dd className="mono">{focus?.spid ?? '—'}</dd>
                    </div>
                    <div>
                      <dt>Base de datos</dt>
                      <dd>{focus?.database || '—'}</dd>
                    </div>
                    <div>
                      <dt>Sesiones</dt>
                      <dd>{formatNumber(event.sessions)}</dd>
                    </div>
                    <div>
                      <dt>Bloqueos</dt>
                      <dd>{formatNumber(event.blocked)}</dd>
                    </div>
                    <div>
                      <dt>Lentas</dt>
                      <dd>{formatNumber(event.slow ?? 0)}</dd>
                    </div>
                    {isBlocking && focus?.waiterSpid ? (
                      <div>
                        <dt>Bloqueado</dt>
                        <dd className="mono">SPID {focus.waiterSpid}</dd>
                      </div>
                    ) : null}
                    {isBlocking && focus?.waitType ? (
                      <div>
                        <dt>Espera</dt>
                        <dd>
                          {focus.waitType} · {formatMs(focus.waitMs)}
                        </dd>
                      </div>
                    ) : null}
                  </dl>

                  <details className="event-log__script">
                    <summary>Ver script del proceso</summary>
                    <pre>
                      {focus?.script?.trim() ||
                        'Sin texto T-SQL registrado para esta lectura.'}
                    </pre>
                  </details>
                </article>
              )
            })}
          </div>
        )}
      </Modal.Body>

      <Modal.Footer>
        <Button
          variant="outline-secondary"
          onClick={onHide}
          className="d-inline-flex align-items-center gap-2"
        >
          <FaXmark aria-hidden="true" />
          Cerrar
        </Button>
      </Modal.Footer>
    </Modal>
  )
}
