# Source attribution

EchoLocal HACS (`https://github.com/ygelfand/echolocal-hacs`), reviewed revision `050e15739e4ed13778d0cd8c0342c7f89629a099`, provides the foundation/reference for this independent integration's discovery and panel lifecycle. The declared-entity join follows its `custom_components/echolocal/entities.py`; device composition follows `src/satellite.ts` and role checks in `src/layout.ts`. Dot artwork is adapted from `src/art.ts` via the earlier local prototype.

Copyright (c) 2026 Yuri Gelfand. MIT license retained as `custom_components/echo_unified/EchoLocal-LICENSE`.

The `echo_unified` namespace, read-only discovery policy, metadata redaction, lifecycle handling and UI composition are local adaptations. EchoLocal is not required at runtime. No upstream project has endorsed or published this integration. No device firmware or voice runtime is included in the package.
