interface RobotProps {
  speaking: boolean;
}

export function Robot({ speaking }: RobotProps) {
  return (
    <div className="robot-anchor" aria-hidden="true">
      <svg
        width="96"
        height="112"
        viewBox="0 0 96 112"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        {/* Antenna */}
        <line x1="50" y1="6" x2="50" y2="18" stroke="#36382E" strokeWidth="3" />
        <circle cx="50" cy="6" r="4" fill="#5BC3EB" stroke="#36382E" strokeWidth="2" />

        {/* Head */}
        <rect x="26" y="18" width="48" height="36" rx="4" fill="#36382E" stroke="#EDE6E3" strokeWidth="2" />
        {/* Eyes */}
        <rect x="35" y="28" width="9" height="8" rx="2" fill="#5BC3EB" />
        <rect x="56" y="28" width="9" height="8" rx="2" fill="#5BC3EB" />
        {/* Mouth moves only while audio plays */}
        <rect
          x="39"
          y="42"
          width="22"
          height="5"
          rx="2"
          fill="#5BC3EB"
          className={speaking ? "robot-mouth-speaking" : ""}
        />

        {/* Neck and torso */}
        <rect x="44" y="54" width="12" height="6" fill="#36382E" />
        <rect x="24" y="60" width="52" height="44" rx="4" fill="#36382E" stroke="#EDE6E3" strokeWidth="2" />
        <rect x="34" y="72" width="32" height="14" rx="2" fill="#5BC3EB" />
        <line x1="38" y1="79" x2="62" y2="79" stroke="#36382E" strokeWidth="2" />

        {/* Pointing arm toward slide */}
        <path d="M24 68 L8 48" stroke="#36382E" strokeWidth="6" strokeLinecap="round" />
        <circle cx="6" cy="45" r="5" fill="#5BC3EB" stroke="#36382E" strokeWidth="2" />
        {/* Resting arm */}
        <path d="M76 68 L86 88" stroke="#36382E" strokeWidth="6" strokeLinecap="round" />
      </svg>
    </div>
  );
}
