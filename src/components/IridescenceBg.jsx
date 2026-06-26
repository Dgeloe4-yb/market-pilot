import { useEffect, useRef } from 'react'
import * as THREE from 'three'

// 自发流动的「油膜彩虹」背景 —— 无鼠标交互(内容页要阅读),只随时间慢慢流动。
// 冷色为主 + 压向白色(底偏白),叠在白底上读起来是淡淡的油膜虹彩。
const VERT = 'void main(){ gl_Position = vec4(position, 1.0); }'

const FRAG = `
precision highp float;
uniform float uTime;
uniform vec2 uRes;

float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p){
  vec2 i = floor(p), f = fract(p);
  float a = hash(i), b = hash(i + vec2(1.0,0.0)), c = hash(i + vec2(0.0,1.0)), d = hash(i + vec2(1.0,1.0));
  vec2 u = f*f*(3.0 - 2.0*f);
  return mix(mix(a,b,u.x), mix(c,d,u.x), u.y);
}
float fbm(vec2 p){ float v=0.0, a=0.5; for(int i=0;i<5;i++){ v += a*noise(p); p *= 2.0; a *= 0.5; } return v; }

// 冷蓝调(对齐登录页):近白浅蓝 → 中蓝 → Digital Blue,带一丝青色油膜微光


void main(){
  vec2 uv = gl_FragCoord.xy / uRes;
  float asp = uRes.x / max(uRes.y, 1.0);
  vec2 p = vec2((uv.x - 0.5) * asp, uv.y - 0.5) * 2.2;
  float t = uTime * 0.16;   // 速度保持

  // 多向无规律域扭曲(不再有径向中心 -> 不自内而外扩散)
  vec2 q = vec2(fbm(p + vec2(0.0, 0.30*t)), fbm(p + vec2(5.2, 1.3) + vec2(-0.25*t, 0.12*t)));
  vec2 r = vec2(fbm(p + 1.6*q + vec2(1.7, 9.2) + vec2(0.20*t, -0.15*t)), fbm(p + 1.6*q + vec2(8.3, 2.8) + vec2(-0.10*t, 0.22*t)));
  float f = fbm(p + 2.0*r);
  float g = fbm(p*1.4 + r + vec2(2.1, -4.4) - vec2(0.08*t, 0.0));

  // 冷蓝渐变(登录页色调)
  vec3 c1 = vec3(0.82, 0.89, 1.00);   // 近白浅蓝
  vec3 c2 = vec3(0.42, 0.64, 1.00);   // 中蓝
  vec3 c3 = vec3(0.13, 0.42, 0.95);   // Digital Blue 深
  vec3 col = mix(c1, c2, smoothstep(0.0, 0.62, f));
  col = mix(col, c3, smoothstep(0.58, 1.0, f));
  col = mix(col, vec3(0.55, 0.86, 0.99), 0.16 * smoothstep(0.62, 1.0, g));  // 一丝青色油膜微光
  col = mix(vec3(1.0), col, 0.92);
  gl_FragColor = vec4(col, 1.0);
}
`

export default function IridescenceBg({ className = '', style }) {
  const mountRef = useRef(null)

  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches

    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    mount.appendChild(renderer.domElement)
    renderer.domElement.style.width = '100%'
    renderer.domElement.style.height = '100%'
    renderer.domElement.style.display = 'block'

    const scene = new THREE.Scene()
    const camera = new THREE.Camera()
    const uniforms = { uTime: { value: 0 }, uRes: { value: new THREE.Vector2(1, 1) } }
    const mat = new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: FRAG, uniforms })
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
      uniforms.uTime.value = 6.0
      renderer.render(scene, camera)   // 静态一帧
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
