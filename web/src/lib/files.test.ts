import { describe, expect, it } from 'vitest'
import { validateFile } from './files'

describe('validateFile', () => {
  it('aceita PDF dentro do limite', () => {
    expect(validateFile({ name: 'a.pdf', type: 'application/pdf', size: 1000 })).toBeNull()
  })

  it('rejeita tipos não suportados', () => {
    expect(validateFile({ name: 'a.txt', type: 'text/plain', size: 10 })).toMatch(/tipo não suportado/)
  })

  it('rejeita ficheiros acima de 10 MB', () => {
    const size = 10 * 1024 * 1024 + 1
    expect(validateFile({ name: 'grande.png', type: 'image/png', size })).toMatch(/maior que 10 MB/)
  })
})
