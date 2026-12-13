import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Credential } from '@/lib/api/credentials'
import { enUS } from '@/lib/locales/en-US'
import { CredentialFormDialog } from './CredentialFormDialog'

// useTranslation is mocked globally in setup.ts (t returns the key string)

const createMutate = vi.hoisted(() => vi.fn())

vi.mock('@/lib/hooks/use-credentials', () => ({
  useCreateCredential: () => ({ isPending: false, mutate: createMutate }),
  useUpdateCredential: () => ({ isPending: false, mutate: vi.fn() }),
}))

// Only Azure comes with registry metadata here, like GET /api/providers
const providers = vi.hoisted(() => [
  {
    name: 'azure',
    display_name: 'Azure OpenAI',
    modalities: ['language'],
    env_configured: false,
    default_api_version: '2024-10-21',
  },
  {
    name: 'volcengine',
    display_name: '火山引擎 豆包录音文件识别 2.0',
    modalities: ['speech_to_text'],
    env_configured: false,
    docs_url: 'https://console.volcengine.com/speech/app',
  },
])

vi.mock('@/lib/hooks/use-providers', () => ({
  useProviders: () => ({ data: providers }),
}))

function renderDialog(provider: string) {
  return render(
    <CredentialFormDialog
      open
      onOpenChange={vi.fn()}
      provider={provider}
    />,
  )
}

describe('CredentialFormDialog', () => {
  beforeEach(() => {
    createMutate.mockClear()
  })

  it('shows the version-path hint for OpenAI-compatible providers', () => {
    renderDialog('openai_compatible')

    expect(
      screen.getByText('apiKeys.openAICompatibleBaseUrlHint'),
    ).toBeInTheDocument()
    expect(
      screen.queryByText('apiKeys.baseUrlOverrideHint'),
    ).not.toBeInTheDocument()
    expect(screen.getByLabelText('apiKeys.baseUrl')).toHaveValue('')
    expect(enUS.apiKeys.openAICompatibleBaseUrlHint).toContain(
      'http://host.docker.internal:1234/v1',
    )
  })

  it('keeps the generic Base URL hint for other URL-based providers', () => {
    renderDialog('ollama')

    expect(screen.getByText('apiKeys.baseUrlOverrideHint')).toBeInTheDocument()
    expect(
      screen.queryByText('apiKeys.openAICompatibleBaseUrlHint'),
    ).not.toBeInTheDocument()
  })

  it('leaves the Azure API version to the backend default unless one is typed', () => {
    renderDialog('azure')

    const versionInput = screen.getByLabelText('apiKeys.apiVersion')
    expect(versionInput).toHaveValue('')
    expect(versionInput).toHaveAttribute('placeholder', '2024-10-21')

    fireEvent.change(screen.getByLabelText('apiKeys.configName'), {
      target: { value: 'Work Azure' },
    })
    fireEvent.change(screen.getByLabelText('models.apiKey'), {
      target: { value: 'azure-key' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'apiKeys.addConfig' }))

    expect(createMutate).toHaveBeenCalledWith(
      expect.objectContaining({ provider: 'azure' }),
      expect.anything(),
    )
    expect(createMutate.mock.lastCall?.[0].api_version).toBeUndefined()
  })

  it('sends a typed Azure API version when creating', () => {
    renderDialog('azure')

    fireEvent.change(screen.getByLabelText('apiKeys.configName'), {
      target: { value: 'Work Azure' },
    })
    fireEvent.change(screen.getByLabelText('models.apiKey'), {
      target: { value: 'azure-key' },
    })
    fireEvent.change(screen.getByLabelText('apiKeys.apiVersion'), {
      target: { value: '2025-01-01-preview' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'apiKeys.addConfig' }))

    expect(createMutate).toHaveBeenCalledWith(
      expect.objectContaining({ provider: 'azure', api_version: '2025-01-01-preview' }),
      expect.anything(),
    )
  })

  it('shows the saved API version when editing an Azure credential', () => {
    const credential: Credential = {
      id: 'credential:azure',
      name: 'Work Azure',
      provider: 'azure',
      modalities: ['language'],
      api_version: '2025-01-01-preview',
      has_api_key: true,
      created: '2026-01-01',
      updated: '2026-01-01',
      model_count: 0,
    }
    render(
      <CredentialFormDialog
        open
        onOpenChange={vi.fn()}
        provider="azure"
        credential={credential}
      />,
    )

    expect(screen.getByLabelText('apiKeys.apiVersion')).toHaveValue(
      '2025-01-01-preview',
    )
  })

  it('has no API version field for other providers', () => {
    renderDialog('openai')

    expect(screen.queryByLabelText('apiKeys.apiVersion')).not.toBeInTheDocument()
  })

  it('requires a name and either an API key or both legacy keys for Volcengine', () => {
    renderDialog('volcengine')

    expect(screen.getByLabelText('apiKeys.volcengineResourceId')).toHaveAttribute(
      'placeholder',
      'volc.seedasr.auc',
    )
    expect(screen.getByLabelText('apiKeys.volcengineDiarization')).not.toBeChecked()
    expect(screen.queryByText(/极速/)).not.toBeInTheDocument()
    const submit = screen.getByRole('button', { name: 'apiKeys.addConfig' })
    expect(submit).toBeDisabled()

    fireEvent.change(screen.getByLabelText('apiKeys.configName'), {
      target: { value: '豆包' },
    })
    fireEvent.change(screen.getByLabelText(/volcengineApiKey/), {
      target: { value: 'new-console-key' },
    })
    expect(submit).toBeEnabled()
    fireEvent.click(submit)

    expect(createMutate).toHaveBeenCalledWith(
      expect.objectContaining({
        provider: 'volcengine',
        name: '豆包',
        api_key: 'new-console-key',
        modalities: ['speech_to_text'],
        enable_speaker_info: false,
      }),
      expect.anything(),
    )
    const payload = createMutate.mock.lastCall?.[0]
    expect(payload.resource_id).toBeUndefined()
    expect(payload.app_key).toBeUndefined()
    expect(payload.access_key).toBeUndefined()
  })

  it('accepts the legacy Volcengine key pair when the API key is empty', () => {
    renderDialog('volcengine')

    fireEvent.change(screen.getByLabelText('apiKeys.configName'), {
      target: { value: '旧版' },
    })
    fireEvent.change(screen.getByLabelText('apiKeys.volcengineAppKey'), {
      target: { value: 'app-id' },
    })
    expect(screen.getByRole('button', { name: 'apiKeys.addConfig' })).toBeDisabled()
    fireEvent.change(screen.getByLabelText('apiKeys.volcengineAccessKey'), {
      target: { value: 'access-secret' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'apiKeys.addConfig' }))

    expect(createMutate).toHaveBeenCalledWith(
      expect.objectContaining({
        app_key: 'app-id',
        access_key: 'access-secret',
      }),
      expect.anything(),
    )
    expect(createMutate.mock.lastCall?.[0].api_key).toBeUndefined()
  })
})
