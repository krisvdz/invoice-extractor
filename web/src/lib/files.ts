export const ALLOWED_TYPES = ['application/pdf', 'image/png', 'image/jpeg']
export const MAX_MB = 10

/** Validação no cliente só melhora a experiência; a API valida sempre de novo. */
export function validateFile(file: Pick<File, 'type' | 'size' | 'name'>): string | null {
  if (!ALLOWED_TYPES.includes(file.type)) {
    return `${file.name}: tipo não suportado (usa PDF, PNG ou JPEG)`
  }
  if (file.size > MAX_MB * 1024 * 1024) {
    return `${file.name}: maior que ${MAX_MB} MB`
  }
  return null
}
