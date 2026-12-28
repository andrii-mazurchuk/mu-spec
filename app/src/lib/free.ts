// The srcdoc of a free page (v6): the frame CSP first, then the agent's page, then the host's colour variables, appended
// AFTER the page's own CSS so the reader's theme always wins. Only plain colour values pass (they go into CSS).
const CSP = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:">`
const COLOR = /^(#[0-9a-fA-F]{3,8}|(rgb|rgba|hsl|hsla|oklch|oklab|lab|lch|color)\([0-9a-zA-Z.,%\s/+-]*\))$/
export const freeSrcdoc = (html: string, theme: { dark: boolean; tokens: Record<string, string> }) => {
  const vars = Object.entries(theme.tokens).filter(([, v]) => COLOR.test(v)).map(([k, v]) => `--${k}:${v}`).join(";")
  return `${CSP}${html}<style>:root{${vars};color-scheme:${theme.dark ? "dark" : "light"}}</style>`
}
