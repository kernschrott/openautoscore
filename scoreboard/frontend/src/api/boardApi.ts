import { request } from './client'

// Erkennungsdienst (Vite leitet /board-api auf dessen /api/v1 weiter): Kalibrierung und Debug-Modus.
const BASE = '/board-api/calibration'

export interface CalibReport {
  edges: number
  mean_mm: number | null
  std_mm: number | null
  ok?: boolean // Kalibrierung plausibel (genug Ringkanten, kleiner Restfehler, Feinabgleich gelungen)
  refined?: boolean
  stage?: string // Stufe der Blockerkennung
  block_err_mm?: number
  rot_ratio?: number
}

// Wie die Drehung der Kamera feststeht: automatisch (Zahlen im Nummernring), per Klick auf die 20 (Rückfall),
// Klick nötig (automatisch nicht erkannt) oder Klick passt nicht. null: noch nicht kalibriert.
export type CalibRotation = 'auto' | 'click' | 'missing' | 'click_bad'

export interface CalibCamera {
  id: number
  name: string
  label20: [number, number] | null
  hasEmpty: boolean
  device: string
  report: CalibReport | null
  rotation: CalibRotation | null
  alive?: boolean // liefert aktuell Bilder (false: ausgefallen oder abgezogen)
}

export interface CalibDevice {
  path: string
  node: string
  name: string
}

export interface CalibStatus {
  calibrated: boolean
  error: string | null
  cameras: CalibCamera[]
  board: Record<string, number> | null
  devices: CalibDevice[]
  source: string
  pipelineError: string | null
  width: number
  height: number
}

export function getCalibStatus(): Promise<CalibStatus> {
  return request(`${BASE}/status`)
}

export function captureReference(): Promise<CalibStatus> {
  return request(`${BASE}/capture`, { method: 'POST' })
}

export function runCalibration(): Promise<CalibStatus> {
  return request(`${BASE}/run`, { method: 'POST' })
}

export function setLabel20(cameraId: number, x: number, y: number): Promise<CalibStatus> {
  return request(`${BASE}/cameras/${cameraId}/label20`, { method: 'PUT', body: JSON.stringify({ x, y }) })
}

export function setDevice(cameraId: number, device: string): Promise<CalibStatus> {
  return request(`${BASE}/cameras/${cameraId}/device`, { method: 'PUT', body: JSON.stringify({ device }) })
}

export const previewUrl = (id: number) => `${BASE}/cameras/${id}/preview.mjpg`
export const emptyUrl = (id: number, nonce: number) => `${BASE}/cameras/${id}/empty.jpg?v=${nonce}`
export const blobsUrl = (id: number, nonce: number) => `${BASE}/cameras/${id}/blobs.jpg?v=${nonce}`

export interface ProbeResult {
  segment: string
  radius_mm: number
}

// Prüfklick: welches Feld liegt nach der Kalibrierung an diesem Bildpunkt?
export function probePoint(cameraId: number, x: number, y: number): Promise<ProbeResult> {
  return request(`${BASE}/cameras/${cameraId}/probe?x=${x.toFixed(1)}&y=${y.toFixed(1)}`)
}

export const overlayUrl = (id: number, nonce: number, live = false) =>
  `${BASE}/cameras/${id}/overlay.jpg?v=${nonce}${live ? '&live=1' : ''}`

export interface DebugState {
  enabled: boolean
  mode: string
  sample: number
  dir: string
}

export function getDebug(): Promise<DebugState> {
  return request('/board-api/debug')
}

export function setDebug(enabled: boolean): Promise<DebugState> {
  return request('/board-api/debug', { method: 'PUT', body: JSON.stringify({ enabled }) })
}

export interface DebugMessage {
  id: number
  time: string
  level: 'info' | 'warn' | 'unsure'
  text: string
}

export interface DebugMessages {
  messages: DebugMessage[]
  last: number
  enabled: boolean
}

export function getDebugMessages(after: number): Promise<DebugMessages> {
  return request(`/board-api/debug/messages?after=${after}`)
}

export const liveUrl = (id: number, nonce: number) => `/board-api/debug/cameras/${id}/live.jpg?t=${nonce}`
