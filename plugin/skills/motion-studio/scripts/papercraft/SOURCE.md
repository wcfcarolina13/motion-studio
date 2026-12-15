# Vendored files

Nothing in this folder is edited. To check a file, compare its hash with the upstream copy.

| Folder | From | Licence |
|---|---|---|
| `lib/`, `examples/` | the Papercraft skill, commit `47495a7fbaa21841a8d6623f862556e41c7c8c58`, `skills/papercraft/assets/` | MIT, `LICENSE` (Copyright (c) 2026 Shikhar) |
| `three/` | three.js 0.187.0, `build/three.core.js` and `build/three.module.js` from the npm package | MIT, `three/LICENSE` |

Papercraft has no numbered releases, so the commit is the version. Its sound and music files (`paper-sound.js`,
`paper-music.js`) are left out on purpose: the owner's rule is recorded sound only, and this look is picture only. Its
harness, life and capture scripts are left out too, because they keep their own clock and the engine needs every frame
to be a pure function of time.

three.js here is separate from `../three.min.js` (r159), which `set3d` uses. Papercraft rewrites parts of three's
shaders, which were tested with r187, so the two versions never share a page global.

    shasum -a 256
    8b0d827036b9cddee51bac26e2c66da1e172ab4fc45e221df35737570341b4c6  lib/paperkit-2d.js
    62c4d63a053b888cf5b2c343007b3eb13614e976da719ff7fca74e34d243e9a0  lib/paperkit-3d.js
    84f18bbae23a47123f823d76fe6f58de1b83fd8dcece6477015fa03c95a0e6c6  lib/paper-motion.js
    51d0cebf34f118838bb1542c059a95c18fdb5565bba52ee875242af23cba9543  examples/countryside.js
    33a96ac7482d7a235fc13bdd2ad1bed221a75b9aff1c73219a5ee1705714824d  examples/built-ground.js
    613e370f76638fdef83926642bf256dc9615684922de1ce1f63a8583e5d78578  three/three.core.js
    104f56145899722094556490d787aae0617cc2fc3382f31df02d724ea1aee341  three/three.module.js
