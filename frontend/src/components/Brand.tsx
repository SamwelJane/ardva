// The platform's own logo, from src/brand. The full logo where there is room for it, the round mark alone on a phone.
export function PlatformLogo({ alt = "Ardva Solutions", large = false }: { alt?: string; large?: boolean }) {
  return <picture>
    {!large && <source media="(max-width: 700px)" srcSet="/assets/brand/ardva-mark.svg" />}
    <img className={`platform-logo${large ? " large" : ""}`} src="/assets/brand/ardva-logo.svg" alt={alt} />
  </picture>;
}
