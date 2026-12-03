import { useEffect, useState } from 'react'
import { api, message, timestamp } from './api'
import type { Settings, Sync } from './api'

export function SettingsPage({ settings, changed, refresh, theme, setTheme, sync }: {
  settings: Settings | null; changed: () => Promise<void>; refresh: () => Promise<void>
  theme: string; setTheme: (theme: string) => void; sync: Sync | null
}) {
  const [url, setUrl] = useState('')
  const [expiry, setExpiry] = useState('')
  const [provider, setProvider] = useState('gemini')
  const [model, setModel] = useState('')
  const [token, setToken] = useState('')
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState({ text: '', error: false })
  const [local, setLocal] = useState<{courses: number; sync_history: { at: string; status: string; message?: string }[]} | null>(null)
  useEffect(() => {
    if (!settings) return
    setUrl(settings.url); setExpiry(settings.expiry); setProvider(settings.provider); setModel(settings.model)
  }, [settings?.url, settings?.expiry, settings?.provider, settings?.model])
  const loadLocal = async () => setLocal(await api('/local'))
  useEffect(() => { loadLocal().catch(() => {}) }, [sync])
  async function run(operation: () => Promise<unknown>, success: string) {
    setBusy(true)
    try { await operation(); await changed(); setFeedback({ text: success, error: false }) }
    catch (e) { setFeedback({ text: message(e), error: true }); await changed().catch(() => {}) }
    finally { setBusy(false) }
  }
  if (!settings) return <p>Carregando preferências…</p>
  return <>
    <div className="intro"><div className="eyebrow"><span className="dot" /> PREFERÊNCIAS</div><h1>Configurações<span className="period">.</span></h1><p>Gerencie integrações, aparência e dados locais.</p></div>
    {feedback.text && <div className={'feedback ' + (feedback.error ? 'error' : '')} role={feedback.error ? 'alert' : 'status'}>{feedback.text}</div>}
    {busy && <p role="status">Processando…</p>}
    <form className="stack" onSubmit={e => { e.preventDefault(); void run(async () => {
      await api('/settings', 'PUT', { url, expiry: expiry || null, provider, model, token: token || null, key: key || null })
      setToken(''); setKey('')
    }, 'Configurações salvas.') }}>
      <section className="surface panel">
        <div className="section-heading"><h2>Canvas LMS</h2><span className="pill">{settings.connections.canvas ?? (settings.canvas_configured ? 'Token configurado' : 'Sem token')}</span></div>
        <div className="form-grid"><label>URL da instituição<input type="url" value={url} placeholder="https://sua-instituicao.instructure.com" onChange={e => setUrl(e.target.value)} /><span className="muted small">Copie apenas o endereço até o domínio, depois de entrar no Canvas.</span></label>
          <label>Expiração do token<input type="date" value={expiry} onChange={e => setExpiry(e.target.value)} /></label>
          <label>Token pessoal<input type="password" autoComplete="new-password" placeholder={settings.canvas_configured ? 'Preencha para substituir' : ''} value={token} onChange={e => setToken(e.target.value)} /></label></div>
        {['soon', 'expired'].includes(settings.expiration) && <p className="warning">{settings.expiration === 'expired' ? 'O token informado está expirado.' : 'O token expira em até sete dias.'}</p>}
        <button className="button primary" disabled={busy}>Salvar configurações</button>
        <div className="actions"><button type="button" className="button" disabled={busy || !settings.canvas_configured} onClick={() => run(() => api('/settings/test/canvas', 'POST'), 'Conexão com o Canvas verificada.')}>Testar conexão</button>
          <button type="button" className="text-button" disabled={busy || !settings.canvas_configured} onClick={() => run(() => api('/settings/credentials/canvas', 'DELETE'), 'Token removido.')}>Remover token</button></div>
        <p className="muted small">{sync ? 'Última sincronização · ' + timestamp(sync.at) : 'Nenhuma sincronização concluída.'}</p>
      </section>
      <section className="surface panel">
        <div className="section-heading"><h2>Inteligência artificial</h2><span className="pill">{settings.connections.ai ?? (settings.ai_configured ? 'Chave configurada' : 'Sem chave')}</span></div>
        <div className="form-grid"><label>Provedor<select value={provider} onChange={e => setProvider(e.target.value)}><option value="gemini">Gemini</option><option value="openai">OpenAI</option></select></label>
          <label>Modelo<input value={model} onChange={e => setModel(e.target.value)} placeholder="ID do modelo habilitado na sua conta" /></label>
          <label>Chave da API<input type="password" autoComplete="new-password" placeholder={settings.ai_configured ? 'Preencha para substituir' : ''} value={key} onChange={e => setKey(e.target.value)} /></label></div>
        <button className="button primary" disabled={busy}>Salvar configurações</button>
        <div className="actions"><button type="button" className="button" disabled={busy || !settings.ai_configured} onClick={() => run(() => api('/settings/test/ai', 'POST'), 'Conexão com a IA verificada.')}>Testar conexão</button>
          <button type="button" className="text-button" disabled={busy || !settings.ai_configured} onClick={() => run(() => api('/settings/credentials/ai', 'DELETE'), 'Chave removida.')}>Remover chave</button></div>
      </section>
    </form>
    <section className="surface panel settings-extra"><h2>Aparência</h2><label>Tema<select value={theme} onChange={e => setTheme(e.target.value)}><option value="light">Claro</option><option value="dark">Escuro</option></select></label></section>
    <section className="surface panel settings-extra"><h2>Dados locais</h2><p className="muted">{local?.courses ?? 0} disciplina(s) armazenada(s) neste ambiente.</p>
      {local?.sync_history.length ? <details><summary>Histórico de sincronização</summary>{[...local.sync_history].reverse().map((row, i) => <p key={i}>{timestamp(row.at)} · {row.status === 'ok' ? 'Concluída' : row.message}</p>)}</details> : null}
      <button className="button" disabled={busy} onClick={() => {
        if (window.confirm('Restaurar exemplos e apagar as edições e cenários demonstrativos?')) void run(async () => {
          await api('/local/reset-demo', 'POST'); await refresh(); await loadLocal()
        }, 'Dados demonstrativos restaurados.')
      }}>Restaurar demonstração</button>
    </section>
  </>
}
