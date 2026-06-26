import { useEffect, useRef } from 'react'
import * as THREE from 'three'

// 柔顺「丝绸/缎面」流动背景 —— 平滑低频折叠 + 微光,缓慢自发流动,无鼠标交互。
// 浅色 + Digital Blue(不要黑灰),适配产品调性。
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

void main(){
  vec2 uv = gl_FragCoord.xy / uRes;
  float asp = uRes.x / max(uRes.y, 1.0);
  vec2 p = vec2(uv.x * asp, uv.y) * 1.4;
  float t = uTime * 0.05;   // 缓慢平滑

  // 平滑域扭曲 -> 大块柔顺褶皱
  vec2 w1 = vec2(fbm(p + vec2(0.0, t)), fbm(p + vec2(3.2, -t) + 2.0));
  vec2 w2 = vec2(fbm(p + 1.4*w1 + vec2(1.7, 8.2) + 0.4*t), fbm(p + 1.4*w1 + vec2(6.1, 2.3) - 0.3*t));
  float v = fbm(p + 1.8*w2);

  // 缎面微光:沿褶皱的柔和高光带
  float fold = sin((p.x*0.8 + p.y*1.1) * 2.0 + (w2.x - w2.y) * 3.0 + v * 3.0 + t * 2.0);
  float sheen = pow(0.5 + 0.5 * fold, 2.5);

  // 浅蓝色调:谷底偏蓝,峰/微光近白
  vec3 deep = vec3(0.60, 0.73, 0.96);
  vec3 lite = vec3(0.94, 0.965, 1.00);
  vec3 col = mix(deep, lite, smoothstep(0.12, 0.95, v));
  col = mix(col, vec3(1.0), sheen * 0.45);
  gl_FragColor = vec4(col, 1.0);
}
`

export default function SilkBg({ className = '', style }) {
  const mountRef = useRef(null)

  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches

    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setClearColor(0xffffff, 0)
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
      uniforms.uTime.value = 5.0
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
