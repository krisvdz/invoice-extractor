import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import UploadBox from './UploadBox'

describe('UploadBox', () => {
  it('envia só os ficheiros válidos e mostra erro para os outros', async () => {
    const onFiles = vi.fn()
    render(<UploadBox onFiles={onFiles} />)

    const pdf = new File(['%PDF'], 'fatura.pdf', { type: 'application/pdf' })
    const txt = new File(['x'], 'nota.txt', { type: 'text/plain' })
    // `applyAccept: false` simula um ficheiro que contornou o filtro do seletor.
    await userEvent.setup({ applyAccept: false }).upload(screen.getByLabelText('Ficheiros de faturas'), [pdf, txt])

    expect(onFiles).toHaveBeenCalledWith([pdf])
    expect(screen.getByRole('alert')).toHaveTextContent('nota.txt: tipo não suportado')
  })

  it('desativa o botão enquanto envia', () => {
    render(<UploadBox onFiles={() => {}} busy />)
    expect(screen.getByRole('button', { name: 'A enviar…' })).toBeDisabled()
  })
})
