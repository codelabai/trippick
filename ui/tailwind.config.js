/** TRIPPICK Tailwind 설정 — Streamlit 위에 얹으므로 preflight(전역 리셋)는 끄고, ui/*.py 의 클래스만 생성한다.
 *  빌드: npm run build:css  →  ui/tailwind.css (커밋 대상)
 *  주의: 클래스 이름은 파이썬 문자열에 '완전한 형태'로 써야 스캔된다(f"bg-{tone}" 같은 조합 금지 — 맵을 쓸 것). */
module.exports = {
  content: ["./ui/**/*.py"],
  corePlugins: { preflight: false, container: false },
  theme: {
    extend: {
      colors: {
        night: "#0b2545",
        ink: "#13293d",
        sub: "#5b7083",
        muted: "#8a9bab",
        line: "#e3e8ee",
        sand: "#f7f3ec",
        paper: "#fffdf9",
        foam: "#eef5f8",
        teal: { DEFAULT: "#0e7490", dark: "#155e75", light: "#67c6dd" },
        sky: { DEFAULT: "#0ea5e9", soft: "#e0f2fe", deep: "#075985" },
        coral: { DEFAULT: "#f97316", dark: "#ea580c", soft: "#ffedd5", light: "#fdba74" },
        leaf: { DEFAULT: "#0f9d63", soft: "#e3f6ec" },
        amber: { DEFAULT: "#d97706", soft: "#fef3e2" },
        rose: { DEFAULT: "#e11d48", soft: "#ffe8ec" },
        violet: { DEFAULT: "#6d4fe0", soft: "#efebfd" },
        board: "#101418",
        flap: "#ffd54a",
      },
      fontFamily: {
        sans: ['"Pretendard Variable"', "Pretendard", "-apple-system", "system-ui", "sans-serif"],
        display: ['"Playfair Display"', "serif"],
        mono: ['"Space Mono"', '"Pretendard Variable"', "Pretendard", "ui-monospace", "monospace"],
        pen: ['"Nanum Pen Script"', "cursive"],
      },
      boxShadow: {
        soft: "0 2px 14px rgba(11,37,69,.07)",
        lift: "0 18px 44px -16px rgba(11,37,69,.32)",
      },
      maxWidth: { site: "1200px" },
    },
  },
};
