import { useEffect, useRef } from 'react'
import * as THREE from 'three'

// 缓慢 3D 起伏的点阵网格 —— 规则结构 + 有秩序的呼吸,干净不抢戏。
// 高度场驱动每个点:凸起→上移/变大/变亮,凹陷→下沉/变小/变淡。无鼠标交互。
const VERT = 'void main(){ gl_Position = vec4(position, 1.0); }'

const FRAG = `
precision highp float;
uniform float uTime;
uniform vec2 uRes;

// 平滑高度场:几道慢正弦叠加 -> 滚动的丘陵起伏
float height(vec2 c){
  float t = uTime * 0.22;
  float h = 0.0;
  h += sin(c.x * 0.55 + t * 0.9);
  h += sin(c.y * 0.48 - t * 0.7);
  h += sin((c.x + c.y) * 0.37 + t * 0.8);
  h += sin((c.x - c.y) * 0.31 - t * 0.6);
  return h * 0.25;   // ~[-1,1]
}

void main(){
  vec2 uv = gl_FragCoord.xy / uRes;
  float asp = uRes.x / max(uRes.y, 1.0);
  vec2 P = vec2(uv.x * asp, uv.y);

  float cell = 0.042;            // 点间距(越小点越密)
  vec2 g = P / cell;
  vec2 id = floor(g);
  vec2 fr = fract(g) - 0.5;

  float h = height(id);
  float hn = clamp(h * 0.5 + 0.5, 0.0, 1.0);

  // 凸起的点上移、变大、变亮;凹陷反之 -> 3D 起伏
  vec2 c = vec2(0.0, -h * 0.14);
  float d = length(fr - c);
  float radius = mix(0.07, 0.19, hn);
  float dot = smoothstep(radius, radius * 0.45, d);

  float a = dot * mix(0.10, 0.52, hn);
  vec3 blue = vec3(0.0, 0.40, 1.0);   // Digital Blue
  gl_FragColor = vec4(blue, a);
}
`

export default function GridFieldBg({ className = '', style }) {
  const mountRef = useRef(null)

  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches

    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, premultipliedAlpha: false })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setClearColor(0x000000, 0)
    mount.appendChild(renderer.domElement)
    renderer.domElement.style.width = '100%'
    renderer.domElement.style.height = '100%'
    renderer.domElement.style.display = 'block'

    const scene = new THREE.Scene()
    const camera = new THREE.Camera()
    const uniforms = { uTime: { value: 0 }, uRes: { value: new THREE.Vector2(1, 1) } }
    const mat = new THREE.ShaderMaterial({
      vertexShader: VERT, fragmentShader: FRAG, uniforms,
      transparent: true, depthWrite: false,
    })
    scene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), mat))

    const pr = renderer.getPixelRatio()
    function resize() {
      const w = mount.clientWidth || 1, h = mount.clientHeight || 1
      renderer.setSize(w, h, false)
      uniforms.uRes.value.set(w * pr, h * pr)
    }
    const ro = new ResizeObserver(resize)
    ro.observe(mount)
    resize()

    let raf = 0
    let running = true
    function loop(now) {
      if (!running) return
      uniforms.uTime.value = now * 0.001
      renderer.render(scene, camera)
      raf = requestAnimationFrame(loop)
    }
    function onVis() {
      if (document.hidden) { running = false; cancelAnimationFrame(raf) }
      else if (!reduce && !running) { running = true; raf = requestAnimationFrame(loop) }
    }
    document.addEventListener('visibilitychange', onVis)

    if (reduce) {
      uniforms.uTime.value = 4.0
      renderer.render(scene, camera)
    } else {
      raf = requestAnimationFrame(loop)
    }

    return () => {
      running = false
      cancelAnimationFrame(raf)
      document.removeEventListener('visibilitychange', onVis)
      ro.disconnect()
      mat.dispose()
      scene.traverse((o) => o.geometry && o.geometry.dispose())
      renderer.dispose()
      if (renderer.domElement.parentNode === mount) mount.removeChild(renderer.domElement)
    }
  }, [])

  return <div ref={mountRef} className={className} style={style} />
}
