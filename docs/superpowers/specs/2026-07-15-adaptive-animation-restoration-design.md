# Adaptive Animation Restoration Design

## Goal

Restore the How it works and Use cases animations on devices that the current production policy incorrectly classifies as incapable, without forcing the heaviest WebGL workload onto every device.

## Confirmed root cause

Production currently uses the first teammate ZIP's animation policy. It returns `static` when any of these are true: viewport width at or below 768px, reduced-motion preference, coarse primary pointer, save-data mode, or reported device memory at or below 4 GiB. `ParticleHead` and `HeroGallery` return before importing Three.js in that mode, so no WebGL canvas is created.

The second teammate ZIP removes those gates and restores the animations, but also raises particle count, DPR, antialiasing, and frame rate for every device. It also contains the pre-fix one-line `ScrollTop` effect, so the ZIP cannot replace the deployed frontend wholesale.

## Integration boundary

Start from the current GitLab `main` and selectively integrate the second ZIP's animation work.

Must preserve:

- the braced `ScrollTop` effect that prevents Edge route-navigation black screens;
- the repository `.gitignore`, backend, deployment files, and production Nginx configuration;
- SSG routing, SEO behavior, API routing, and the existing route-scroll regression test;
- generated `dist` as a build artifact rather than committed source.

May change only animation policy, animation components, their scoped CSS, package metadata needed by their tests, and animation-specific tests.

## Runtime policy

The policy has two independent decisions:

1. Motion mode: `animated` or `static`.
2. Animated quality: `high`, `balanced`, or `low`.

`prefers-reduced-motion: reduce` selects `static`. The page must retain a complete visible fallback, but continuous decorative movement does not run.

All other environments select `animated`. A coarse pointer never disables animation because a touchscreen is not evidence of weak graphics capability.

Quality selection:

| Quality | Conditions | Particle target | Feature target | FPS cap | DPR cap | Antialias |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| high | Desktop width above 1024px and reported memory at least 8 GiB | 140,000 | 5,200 | 60 | 2.0 for ParticleHead, 1.8 for Film Gallery | Film Gallery on |
| balanced | Capability is unknown or between high and low | 62,000 | 3,000 | 45 | 1.5 | Film Gallery off |
| low | Width at or below 768px, save-data enabled, or reported memory at or below 4 GiB | 28,000 | 1,600 | 30 | 1.25 | off |

Values between 769px and 1024px use `balanced` unless another low-quality condition applies. Missing `deviceMemory` does not disable animation and does not qualify for `high` by itself.

## Component behavior

### ParticleHead

- Initialize Three.js for every animated quality tier.
- Choose particle budgets, DPR, and FPS from the runtime profile.
- Retain the second ZIP's progressive, null-safe cleanup so partial WebGL initialization cannot leak resources.
- Pause offscreen and while the document is hidden.
- Keep the existing static face fallback visible until the first successful render and whenever initialization fails.

### Use cases Film Gallery

- Initialize on every animated tier, including low-memory and touch devices.
- Apply tier-specific FPS, DPR, and antialias settings.
- Retain the static film underneath as the loading/error fallback.
- Pause offscreen and while the document is hidden.

### Scenario Catalog

- Use the scrollable film strip at all viewport sizes.
- Auto-scroll on all animated tiers; user interaction may pin/manual-scroll it as before.
- Keep speed time-based so an FPS cap does not change apparent scroll speed.
- Remain fully readable in static/reduced-motion mode.

### Other public animation

- Retain the second ZIP's hydration-safe `Reveal` entrance behavior and restored mobile film layout.
- Let DotField use the quality FPS cap and pause when hidden.

## Failure handling

- A Three.js import, renderer creation, texture load, or WebGL context failure leaves the static fallback visible.
- No animation failure may clear page content or break routing.
- Cleanup must be idempotent and safe after partial initialization.
- `webglcontextlost` must not produce an uncaught page error; the fallback remains available.

## Verification

Automated tests must cover:

- 8 GiB desktop selects `high` and animates;
- missing memory selects `balanced` and animates;
- 4 GiB, save-data, and narrow viewport select `low` and still animate;
- coarse pointer alone does not lower or disable animation;
- reduced-motion selects `static` with visible fallback content;
- the Edge route-scroll effect remains braced;
- production build and the complete existing test suite pass.

Browser verification must cover normal desktop, simulated 4 GiB desktop, touch/coarse pointer, reduced motion, and a narrow viewport. It must assert canvas creation or fallback visibility, Scenario Catalog movement where motion is enabled, no page errors, and same-document navigation without a black screen.

## Non-goals

- No backend, Nginx, authentication, SEO copy, legal copy, or product-content changes.
- No new user-facing animation settings panel.
- No deployment or merge before the MR is reviewed and explicitly confirmed.
