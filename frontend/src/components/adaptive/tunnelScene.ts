import { Color, CylinderGeometry, DoubleSide, InstancedMesh, Matrix4, Mesh, MeshBasicMaterial, PerspectiveCamera, Scene, ShaderMaterial, SphereGeometry, Vector3, type BufferGeometry, type Material } from 'three'
import { LineMaterial } from 'three/examples/jsm/lines/LineMaterial.js'
import { LineSegments2 } from 'three/examples/jsm/lines/LineSegments2.js'
import { LineSegmentsGeometry } from 'three/examples/jsm/lines/LineSegmentsGeometry.js'
import { TUNNEL_LENGTH, type TunnelPoint } from '../../utils/trajectory'
import { createRenderer, rgb } from '../visual/scenes/common'

// The behaviour tunnel: x and y are the two axes of the behaviour map (region = radius 1), z is time. Every position is a stored value.
// It draws only when asked (no loop), in at most 8 draw calls.
const TONE = { inside: '#8f989f', outside: '#ff9446', stem: '#7a4a28', month: '#25503a', region: '#4dff9a', signal: '#ff6b6b', now: '#eef1f3' }
const FOV = 15, FLAT_FOV = 2, HALF = TUNNEL_LENGTH / 2, RING = 64

/** Yaw and pitch in degrees. `turn` 0 = seen from the oldest end (the behaviour map), 1 = from the side. */
export interface TunnelPose { yaw: number; pitch: number; turn: number }
export interface ScreenPoint { x: number; y: number }
export interface TunnelScene {
  resize(width: number, height: number, dpr: number): void
  /** `until`: the path is bright up to this day and faint after it. `current`: the marked day. */
  setDays(until: number, current: TunnelPoint | null): void
  render(pose: TunnelPose): void
  /** Nearest day within `reach` CSS pixels of a position in the last rendered picture. */
  nearest(x: number, y: number, reach: number): number | null
  /** Free places under the two ends of the tunnel for date labels of this half width: below the tube and below any day drawn there. */
  ends(halfWidth: number): { oldest: ScreenPoint; newest: ScreenPoint }
  readonly drawCalls: number
  dispose(): void
}

const circle = (z: number) => Array.from({ length: RING }, (_, i) => { const a = (i / RING) * 2 * Math.PI, b = ((i + 1) / RING) * 2 * Math.PI; return [Math.cos(a), Math.sin(a), z, Math.cos(b), Math.sin(b), z] }).flat()
/** How many of the ascending day indices are at or before `until`. */
const upTo = (ends: number[], until: number) => { let n = 0; while (n < ends.length && ends[n] <= until) n += 1; return n }

export function createTunnelScene(canvas: HTMLCanvasElement, days: ReadonlyArray<TunnelPoint | null>): TunnelScene {
  const renderer = createRenderer(canvas, false)
  const scene = new Scene(), camera = new PerspectiveCamera(FOV, 1, 0.1, 400)
  const garbage: Array<BufferGeometry | Material> = []
  const keep = <T extends BufferGeometry | Material>(item: T) => { garbage.push(item); return item }
  const tone = (hex: string) => new Color(hex).toArray()
  const lines = (positions: number[], width: number, look: { colors?: number[]; color?: string; opacity?: number; order?: number }) => {
    const geometry = keep(new LineSegmentsGeometry())
    geometry.setPositions(positions)
    if (look.colors) geometry.setColors(look.colors)
    const material = keep(new LineMaterial({ linewidth: width, transparent: true, depthWrite: false, opacity: look.opacity ?? 1, vertexColors: Boolean(look.colors), color: look.color ? new Color(look.color).getHex() : 0xffffff }))
    const mesh = new LineSegments2(geometry, material)
    mesh.renderOrder = look.order ?? 1
    mesh.frustumCulled = false
    if (positions.length > 0) scene.add(mesh)
    return { mesh, geometry, material }
  }

  const tube = new Mesh(keep(new CylinderGeometry(1, 1, TUNNEL_LENGTH, RING, 1, true).rotateX(Math.PI / 2)), keep(new ShaderMaterial({
    transparent: true, depthWrite: false, side: DoubleSide, uniforms: { uColor: { value: rgb(TONE.region) } },
    vertexShader: 'varying vec3 n; varying vec3 v; void main() { vec4 mv = modelViewMatrix * vec4(position, 1.0); n = normalize(normalMatrix * normal); v = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }',
    fragmentShader: 'uniform vec3 uColor; varying vec3 n; varying vec3 v; void main() { float rim = pow(1.0 - abs(dot(normalize(n), normalize(v))), 2.0); gl_FragColor = vec4(uColor, 0.035 + 0.22 * rim); }',
  })))
  scene.add(tube)

  const placed = days.filter((p): p is TunnelPoint => p !== null), signals = placed.filter((p) => p.signal)
  const path: number[] = [], pathColors: number[] = [], pathEnds: number[] = [], stems: number[] = [], stemEnds: number[] = [], months: number[] = []
  const inside = tone(TONE.inside), outside = tone(TONE.outside)
  days.forEach((p, i) => {
    if (!p) return
    const before = days[i - 1]
    if (before) { path.push(before.x, before.y, before.z, p.x, p.y, p.z); const c = p.outside ? outside : inside; pathColors.push(...c, ...c); pathEnds.push(i) }
    const radius = Math.hypot(p.x, p.y)
    if (p.outside && radius > 0) { stems.push(p.x / radius, p.y / radius, p.z, p.x, p.y, p.z); stemEnds.push(i) }
    if (before && before.date.slice(0, 7) !== p.date.slice(0, 7)) months.push(...circle(p.z))
  })
  lines([...months], 1, { color: TONE.month })
  lines(circle(-HALF), 1.5, { color: TONE.region })
  lines(path, 1.5, { colors: pathColors, opacity: 0.22, order: 2 })      // the whole window, faint
  const stem = lines(stems, 1, { color: TONE.stem, order: 3 }), trail = lines(path, 2, { colors: pathColors, order: 4 })
  const slice = lines(circle(0), 2, { color: TONE.region, order: 5 })

  const dots = new InstancedMesh(keep(new SphereGeometry(0.05, 12, 8)), keep(new MeshBasicMaterial({ color: TONE.signal, transparent: true })), Math.max(1, signals.length))
  dots.count = signals.length; dots.frustumCulled = false; dots.renderOrder = 6
  if (signals.length > 0) scene.add(dots)
  const now = new Mesh(keep(new SphereGeometry(0.08, 20, 14)), keep(new MeshBasicMaterial({ color: TONE.now, transparent: true, depthTest: false })))
  now.renderOrder = 7
  scene.add(now)

  let width = 1, height = 1, stretch = 1, marked: TunnelPoint | null = null      // stretch: a narrow screen gets a shorter time axis, so the tube stays readable
  const outline = [HALF, -HALF].flatMap((z) => Array.from({ length: 16 }, (_, i) => new Vector3(Math.cos((i / 8) * Math.PI), Math.sin((i / 8) * Math.PI), z)))
  const bounds = [...outline, ...placed.map((p) => new Vector3(p.x, p.y, p.z))]
  const probe = new Vector3(), right = new Vector3(), up = new Vector3(), back = new Vector3(), centre = new Vector3()
  const matrix = new Matrix4()

  const fitTime = () => {
    scene.children.forEach((child) => { if (child !== now && child !== dots && child !== slice.mesh) child.scale.z = stretch })
    signals.forEach((p, i) => dots.setMatrixAt(i, matrix.makeTranslation(p.x, p.y, p.z * stretch)))
    dots.instanceMatrix.needsUpdate = true
    place()
  }
  const place = () => {
    now.visible = slice.mesh.visible = marked !== null
    if (!marked) return
    now.position.set(marked.x, marked.y, marked.z * stretch)
    slice.mesh.position.z = marked.z * stretch
    slice.material.color.set(marked.outside ? TONE.outside : TONE.region)
  }
  const project = (p: { x: number; y: number; z: number }) => {
    probe.set(p.x, p.y, p.z * stretch).project(camera)
    return { x: ((probe.x + 1) / 2) * width, y: ((1 - probe.y) / 2) * height }
  }

  return {
    resize(w, h, dpr) {
      width = w; height = h
      stretch = Math.min(1, Math.max(0.36, (w / h) * 0.34))
      renderer.setPixelRatio(dpr); renderer.setSize(w, h, false)
      camera.aspect = w / h
      fitTime()
    },
    setDays(until, current) {
      trail.geometry.instanceCount = upTo(pathEnds, until)
      stem.geometry.instanceCount = upTo(stemEnds, until)
      dots.count = signals.filter((p) => p.index <= until).length
      trail.mesh.visible = trail.geometry.instanceCount > 0; stem.mesh.visible = stem.geometry.instanceCount > 0; dots.visible = dots.count > 0
      marked = current
      place()
    },
    render({ yaw, pitch, turn }) {
      const a = (yaw * Math.PI) / 180, b = (pitch * Math.PI) / 180
      camera.fov = FLAT_FOV + (FOV - FLAT_FOV) * turn
      back.set(Math.sin(a) * Math.cos(b), Math.sin(b), Math.cos(a) * Math.cos(b))
      camera.position.copy(back); camera.up.set(0, 1, 0); camera.lookAt(0, 0, 0)
      right.set(1, 0, 0).applyQuaternion(camera.quaternion); up.set(0, 1, 0).applyQuaternion(camera.quaternion)
      // Frame the tube and every day. The distance follows the field of view, so the picture keeps its size while the view turns.
      const tan = Math.tan((camera.fov * Math.PI) / 360)
      let distance = 3 / tan
      centre.set(0, 0, 0)
      for (let pass = 0; pass < 7; pass += 1) {
        let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
        for (const p of bounds) {
          probe.set(p.x - centre.x, p.y - centre.y, p.z * stretch - centre.z)
          const depth = Math.max(0.1, distance - probe.dot(back)) * tan, sx = probe.dot(right) / (depth * camera.aspect), sy = probe.dot(up) / depth
          if (sx < x0) x0 = sx; if (sx > x1) x1 = sx; if (sy < y0) y0 = sy; if (sy > y1) y1 = sy
        }
        centre.addScaledVector(right, ((x0 + x1) / 2) * distance * tan * camera.aspect).addScaledVector(up, ((y0 + y1) / 2) * distance * tan)
        distance *= Math.max((x1 - x0) / 2 / 0.93, (y1 - y0) / 2 / 0.8)      // room for the date labels
      }
      camera.position.copy(centre).addScaledVector(back, distance)
      camera.near = Math.max(0.1, distance - 12); camera.far = distance + 12
      camera.updateProjectionMatrix(); camera.updateMatrixWorld()
      renderer.render(scene, camera)
    },
    nearest(x, y, reach) {
      let best: number | null = null, gap = reach
      for (const p of placed) { const at = project(p), d = Math.hypot(at.x - x, at.y - y); if (d < gap) { gap = d; best = p.index } }
      return best
    },
    ends(halfWidth) {
      const drawn = bounds.map(project)
      const under = (z: number) => {
        const rim = outline.filter((p) => p.z === z).map(project), centreX = rim.reduce((sum, p) => sum + p.x, 0) / rim.length
        const x = Math.min(Math.max(centreX, halfWidth + 4), Math.max(halfWidth + 4, width - halfWidth - 4))
        return { x, y: Math.max(...rim.map((p) => p.y), ...drawn.filter((p) => Math.abs(p.x - x) < halfWidth + 6).map((p) => p.y)) }
      }
      return { oldest: under(HALF), newest: under(-HALF) }
    },
    get drawCalls() { return renderer.info.render.calls },
    dispose() {
      garbage.forEach((item) => item.dispose())
      dots.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
    },
  }
}
