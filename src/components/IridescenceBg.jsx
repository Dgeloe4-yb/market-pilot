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

// HSL -> RGB,把色相锁死在冷色带,保证不跳暖色
vec3 hsl2rgb(vec3 c){
  vec3 rgb = clamp(abs(mod(c.x*6.0 + vec3(0.0,4.0,2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
  return c.z + c.y * (rgb - 0.5) * (1.0 - abs(2.0*c.z - 1.0));
}

void main(){
  vec2 uv = gl_FragCoord.xy / uRes;
  float asp = uRes.x / max(uRes.y, 1.0);
  vec2 p = vec2(uv.x * asp, uv.y) * 1.6;
  float t = uTime * 0.04;

  // 域扭曲制造油膜流动
  vec2 q = vec2(fbm(p + vec2(0.0, t)), fbm(p + vec2(3.7, -t) + 1.3));
  vec2 r = vec2(fbm(p + 2.2*q + vec2(1.7, 9.2) + 0.15*t), fbm(p + 2.2*q + vec2(8.3, 2.8) - 0.12*t));
  float f = fbm(p + 2.5*r);

  float n1 = f*0.9 + (r.x - r.y)*0.5 + t*0.25;
  float n2 = fbm(p*1.3 + r + vec2(2.1, -4.4) - 0.1*t);
  float h = 0.57 + 0.12 * sin(6.28318 * n1);   // 色相只在 青↔蓝↔紫蓝 之间漂移
  float s = 0.32 + 0.22 * n2;                  // 低-中饱和(粉彩油膜)
  float l = 0.86 + 0.07 * (f - 0.5);           // 高亮度 -> 底偏白
  vec3 col = hsl2rgb(vec3(h, s, l));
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
