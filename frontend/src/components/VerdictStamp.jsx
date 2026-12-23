import { useId } from "react";

const VERDICT_CONFIG = {
  GENUINE:       { color: "#047857", lines: ["GENUINE"],           fontSize: 23 },
  SUSPICIOUS:    { color: "#B45309", lines: ["SUSPICIOUS"],        fontSize: 16 },
  FAKE:          { color: "#DC2626", lines: ["NOT", "GENUINE"],    fontSize: 20 },
  UNVERIFIED:    { color: "#475569", lines: ["UNVERIFIED"],        fontSize: 14 },
  ERROR:         { color: "#475569", lines: ["UNREADABLE"],        fontSize: 14 },
  NETWORK_ERROR: { color: "#DC2626", lines: ["SERVER", "OFFLINE"], fontSize: 16 },
  SERVER_ERROR:  { color: "#DC2626", lines: ["SERVER", "ERROR"],   fontSize: 18 },
};

export default function VerdictStamp({ verdict, confidence }) {
  const uid = useId();
  const config = VERDICT_CONFIG[verdict] ?? VERDICT_CONFIG.ERROR;
  const { color, lines, fontSize } = config;
  const subtext =
    verdict === "SERVER_ERROR"
      ? "BACKEND ERROR"
      : verdict === "NETWORK_ERROR"
      ? "BACKEND UNREACHABLE"
      : verdict === "ERROR"
      ? "FILE UNREADABLE"
      : verdict === "UNVERIFIED"
      ? "RECORD UNAVAILABLE"
      : `${confidence}% MATCH`;

  const ringId = `stampRing-${uid}`;

  return (
    <div className="w-28 h-28 shrink-0 animate-stamp select-none">
      <svg
        viewBox="0 0 200 200"
        className="w-full h-full"
        role="img"
        aria-label={`${lines.join(" ")}, ${subtext}`}
      >
        <g id={ringId} transform="rotate(-4 100 100)">
          <circle
            cx="100"
            cy="100"
            r="86"
            fill="none"
            stroke={color}
            strokeWidth="3.5"
            strokeDasharray="4 4"
          />
          <circle cx="100" cy="100" r="74" fill="none" stroke={color} strokeWidth="1.8" />

          {lines.length === 1 ? (
            <text
              x="100"
              y="102"
              textAnchor="middle"
              fontFamily="'Plus Jakarta Sans', Inter, sans-serif"
              fontWeight="700"
              fontSize={fontSize}
              fill={color}
              letterSpacing="1.2"
            >
              {lines[0]}
            </text>
          ) : (
            <>
              <text
                x="100"
                y="90"
                textAnchor="middle"
                fontFamily="'Plus Jakarta Sans', Inter, sans-serif"
                fontWeight="700"
                fontSize={fontSize}
                fill={color}
                letterSpacing="1.2"
              >
                {lines[0]}
              </text>
              <text
                x="100"
                y="114"
                textAnchor="middle"
                fontFamily="'Plus Jakarta Sans', Inter, sans-serif"
                fontWeight="700"
                fontSize={fontSize}
                fill={color}
                letterSpacing="1.2"
              >
                {lines[1]}
              </text>
            </>
          )}

          <text
            x="100"
            y={lines.length === 1 ? 125 : 137}
            textAnchor="middle"
            fontFamily="'JetBrains Mono', monospace"
            fontWeight="500"
            fontSize="9.5"
            fill={color}
            letterSpacing="1.4"
          >
            {subtext}
          </text>
        </g>
      </svg>
    </div>
  );
}
