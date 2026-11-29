/** Original architectural concept artwork. Not a generated/approved game scene. */
export function SceneArtwork() {
  return <svg className="scene-artwork" viewBox="0 0 1600 1000" fill="none" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <defs>
      <linearGradient id="hall-wall" x1="0" y1="0" x2="1600" y2="1000" gradientUnits="userSpaceOnUse"><stop stopColor="#080b10" /><stop offset=".55" stopColor="#303b42" /><stop offset="1" stopColor="#121316" /></linearGradient>
      <linearGradient id="hall-light" x1="970" y1="100" x2="1060" y2="850" gradientUnits="userSpaceOnUse"><stop stopColor="#acb8bd" /><stop offset=".55" stopColor="#63717a" /><stop offset="1" stopColor="#29363b" /></linearGradient>
      <linearGradient id="hall-floor" x1="800" y1="530" x2="800" y2="1000" gradientUnits="userSpaceOnUse"><stop stopColor="#404548" /><stop offset="1" stopColor="#0c0e12" /></linearGradient>
      <linearGradient id="hall-rose" x1="0" y1="1000" x2="1500" y2="0" gradientUnits="userSpaceOnUse"><stop stopColor="#87535e" stopOpacity=".32" /><stop offset=".65" stopColor="#101419" stopOpacity="0" /></linearGradient>
      <filter id="hall-grain"><feTurbulence type="fractalNoise" baseFrequency=".75" numOctaves="3" stitchTiles="stitch" /><feColorMatrix type="saturate" values="0" /></filter>
    </defs>
    <path fill="url(#hall-wall)" d="M0 0h1600v1000H0z" />
    <path d="M0 1000 778 510h170l652 490H0Z" fill="url(#hall-floor)" />
    <path d="m0 0 735 410v180L0 1000V0Z" fill="#0c1016" />
    <path d="m1600 0-650 405v177l650 418V0Z" fill="#161d23" />
    <path d="m906 195 191-89v612l-191-96V195Z" fill="url(#hall-light)" />
    <path d="m1132 85 228-107v872l-228-116V85Z" fill="url(#hall-light)" opacity=".8" />
    <path d="m1402-38 198-95v1133l-198-133V-38Z" fill="url(#hall-light)" opacity=".6" />
    <path d="m858 265 32-14v357l-32-15V265Z" fill="#8b989d" opacity=".5" />
    <path d="m784 360 55-30v248l-55 33V360Z" fill="#080d12" />
    <path d="m907 337 191-19m35-26 228-31m42-32 197-28M906 481l191 23m36 8 228 48m41 9 198 53" stroke="#1a232b" strokeWidth="12" />
    <path d="m1003 150-1 520m238-635-1 752m256-880-1 1018" stroke="#29333a" strokeWidth="8" />
    <path d="m1097 718 415 282M906 622l103 378m-267-420L419 1000m-187-261 1136 1" stroke="#737176" strokeOpacity=".12" />
    <path d="m0 0 744 412m856-412L948 404" stroke="#9cabb0" strokeOpacity=".16" strokeWidth="2" />
    <path d="m1030 760 187 80 240 160H904l126-240Z" fill="#c5c5ba" opacity=".045" />
    <path fill="url(#hall-rose)" d="M0 0h1600v1000H0z" />
    <path filter="url(#hall-grain)" opacity=".045" d="M0 0h1600v1000H0z" />
  </svg>;
}
