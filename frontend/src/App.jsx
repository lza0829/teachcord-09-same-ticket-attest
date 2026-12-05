import React, { useCallback, useEffect, useState } from 'react'

const PAGES = ["教索屏", "录点链", "回放轨", "急停栓", "围栏区", "关节态", "传感册", "教索核"]
const LIST_MAP = {
  录点链: '录点链',
  回放轨: '回放轨',
  急停栓: '急停栓',
  围栏区: '围栏区',
  关节态: '关节态',
  传感册: '传感册',
  教索核: null,
  教索屏: null,
}

// 录点链原表列序：CRC 号先露，段身份紧随
const 录点列序 = ['CRC证号', '段号', '点号', '臂号', '封印态', '摘要指纹', '封时', '序', '态', '位姿摘要']

async function api(path, opts) {
  const r = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}

function 回执文案(path, r) {
  if (!r || typeof r !== 'object') return String(r)
  if (r.ok === false) return `未成：${r.错码 || '未知原因'}`
  if (path.includes('清场归零')) return `已清场。急停${r.急停 || '松'}，围栏 ${r.围栏 ?? '—'} 区开着。`
  if (path.includes('灌一撮录点')) {
    const rows = r.行 || []
    const list = rows.map((x) => `${x.点号}（序 ${x.序}，CRC ${x.CRC证号 || '空'}）`).join('、')
    return `已灌录点 ${rows.length} 条并逐条钉 CRC 封印：${list}。`
  }
  if (path.includes('航CRC/提交段')) return `已提交航点段 ${r.段号} 并同窗钉 CRC 封印：${r.CRC证号}`
  if (path.includes('航CRC/抽封印')) return `已抽掉 ${r.段号} 的 CRC 封印（段行保留），再开回放必红。`
  if (path.includes('航CRC/半写')) return `已对 ${r.段号} 注入半写：指纹砍半剩 ${r.指纹长} 位，重拉闸判「航CRC半写残」。`
  if (path.includes('航CRC/补封印')) return `已为 ${r.段号} 按段载荷重算补回完整 CRC 封印。`
  if (path.includes('开回放')) return `已开回放。轨号 ${r.轨号 || '—'}，进度序 ${r.进度序 ?? '—'}。`
  if (path.includes('扳急停')) return `急停已扳。打断回放轨 ${r.打断轨 ?? 0} 条。`
  if (path.includes('松急停')) return `急停已松。`
  if (path.includes('半截录点')) return r.半截脏 ? '已打半截录点脏标，教索核会未齐。' : '半截录点已执行。'
  return '操作完成。'
}

function Crc封印表({ 册, 可操作, onAct }) {
  if (!册 || 册.length === 0) {
    return <p className="hint">暂无航点段 CRC 封印记录：先在「录点链」提交航点段（提交与封印同窗）。</p>
  }
  return (
    <div className="crc-wrap">
      <table className="crc-table">
        <thead>
          <tr>
            <th>CRC号（航CRC）</th>
            <th>段号</th>
            <th>臂号</th>
            <th>封印有无</th>
            <th>摘要指纹</th>
            <th>段徽</th>
            {可操作 && <th>处置（点验）</th>}
          </tr>
        </thead>
        <tbody>
          {册.map((r, i) => (
            <tr key={`${r.段号}-${i}`} className={r.封印有无 ? 'crc-row-ok' : 'crc-row-bad'}>
              <td className="crc-no">{r.CRC号 || <span className="muted">空</span>}</td>
              <td className="mono">{r.段号}</td>
              <td>{r.臂号}</td>
              <td>
                {r.封印有无
                  ? <span className="tag tag-ok">有封印</span>
                  : <span className="tag tag-bad">无封印</span>}
              </td>
              <td className="fp mono" title={r.摘要指纹}>{r.摘要指纹 || <span className="muted">—</span>}</td>
              <td>
                {r.封印有无
                  ? <span className="badge badge-ok">CRC封印·可放成</span>
                  : <span className="badge badge-bad">禁放：{r.核验 || '无证'}</span>}
              </td>
              {可操作 && (
                <td className="row-acts">
                  {r.封印有无 ? (
                    <>
                      <button className="mini" onClick={() => onAct('/api/航CRC/抽封印', { 段号: r.段号 })}>抽封印</button>
                      <button className="mini warn" onClick={() => onAct('/api/航CRC/半写', { 段号: r.段号 })}>砍半</button>
                    </>
                  ) : (
                    <button className="mini ok" onClick={() => onAct('/api/航CRC/补封印', { 段号: r.段号 })}>补封印</button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">
        口径：CRC 封印只认录点链段侧列（CRC号/摘要指纹/封印态）一条权威线；
        无封印、砍半残、摘要漂、邻段票串一律失败闭，段徽不得画成放成。
      </p>
    </div>
  )
}

export default function App() {
  const [page, setPage] = useState('教索屏')
  const [概, set概] = useState(null)
  const [rows, setRows] = useState([])
  const [核, set核] = useState(null)
  const [crc册, setCrc册] = useState([])
  const [新段号, set新段号] = useState('')
  const [msg, setMsg] = useState('')

  const refresh = useCallback(async () => {
    const g = await api('/api/情概况')
    set概(g)
    if (page === '教索核') {
      const k = await api('/api/教索核')
      set核(k)
      setCrc册(k.航CRC段册 || [])
      setRows([])
    } else if (page === '录点链') {
      setRows(await api('/api/列表/录点链'))
      set核(null)
      setCrc册(await api('/api/航CRC/段册'))
    } else if (LIST_MAP[page]) {
      setRows(await api('/api/列表/' + LIST_MAP[page]))
      set核(null)
      setCrc册([])
    } else {
      setRows([])
      set核(null)
      setCrc册([])
    }
  }, [page])

  useEffect(() => { refresh().catch((e) => setMsg(String(e))) }, [refresh])

  async function act(path, body) {
    setMsg('')
    try {
      const r = await api(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined })
      setMsg(回执文案(path, r))
      await refresh()
    } catch (e) {
      setMsg(`失败：${e.message || String(e)}`)
    }
  }

  const cols = rows[0] ? Object.keys(rows[0]) : []
  const orderedCols = page === '录点链'
    ? [...cols].sort((a, b) => {
        const ia = 录点列序.indexOf(a)
        const ib = 录点列序.indexOf(b)
        return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib)
      })
    : cols

  async function 提交示例段() {
    const 段号 = 新段号.trim() || `WP-UI-${Date.now()}`
    set新段号('')
    await act('/api/航CRC/提交段', { 段号, 臂号: '臂甲', 位姿数据: `ui-${段号}` })
  }

  return (
    <div className="shell">
      <header className="hero">
        <div>
          <p className="eyebrow">机器人示教控制</p>
          <h1>教索</h1>
          <p className="lede">录点成链，航点段 CRC 封印，回放受急停与围栏约束。</p>
        </div>
        <div className="stats">
          <div><b>{概?.录点活 ?? '—'}</b><span>录点活</span></div>
          <div><b>{概?.回放中 ?? '—'}</b><span>回放中</span></div>
          <div className={概?.急停态 === '扳' ? 'danger' : ''}><b>{概?.急停态 ?? '—'}</b><span>急停</span></div>
        </div>
      </header>

      <main className="panel">
        {page === '教索屏' && (
          <section>
            <h2>教索屏</h2>
            <div className="actions">
              <button onClick={() => act('/api/清场归零')}>清场归零</button>
              <button onClick={() => act('/api/灌一撮录点', { 条数: 3 })}>灌一撮录点（带CRC封印）</button>
              <button onClick={() => act('/api/开回放')}>开回放</button>
              <button className="warn" onClick={() => act('/api/扳急停')}>扳急停</button>
              <button onClick={() => act('/api/松急停')}>松急停</button>
              <button onClick={() => act('/api/半截录点')}>半截录点</button>
            </div>
            <p className="hint">先清场灌点（每段同窗钉航CRC封印），再开回放；CRC 缺封印/半写/抽封时回放失败闭。</p>
          </section>
        )}

        {page === '教索核' && 核 && (
          <section>
            <h2>教索核</h2>
            <p className={核.核对位 === '通过' ? 'ok' : 'bad'}>核对位：{核.核对位}</p>
            <p className={核.航CRC封印齐 ? 'ok' : 'bad'}>
              航CRC核：{核.航CRC核对位}
              {核.航CRC错码 ? `（${核.航CRC错码}）` : '（臂号/段号/摘要/证号可核）'}
            </p>

            <div className="crc-card">
              <h3>航点段 CRC 封印核（CRC号先露）</h3>
              <Crc封印表 册={crc册} 可操作={false} />
            </div>

            <table>
              <tbody>
                {Object.entries(核)
                  .filter(([, v]) => typeof v !== 'object')
                  .map(([k, v]) => (
                    <tr key={k}><th>{k}</th><td>{String(v)}</td></tr>
                  ))}
              </tbody>
            </table>
          </section>
        )}

        {LIST_MAP[page] && (
          <section>
            <h2>{page}</h2>
            <div className="actions">
              {page === '录点链' && <button onClick={() => act('/api/灌一撮录点', { 条数: 3 })}>灌一撮录点（带CRC封印）</button>}
              {page === '回放轨' && <button onClick={() => act('/api/开回放')}>开回放</button>}
              {page === '急停栓' && (
                <>
                  <button className="warn" onClick={() => act('/api/扳急停')}>扳急停</button>
                  <button onClick={() => act('/api/松急停')}>松急停</button>
                </>
              )}
            </div>
            <table>
              <thead>
                <tr>{orderedCols.map((c) => <th key={c}>{c}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((row, i) => (
                  <tr key={i}>
                    {orderedCols.map((c) => <td key={c}>{String(row[c] ?? '')}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>

            {page === '录点链' && (
              <div className="crc-card">
                <h3>航点段 CRC 封印模块（wp_crc_gate）</h3>
                <div className="actions crc-submit">
                  <input
                    className="crc-input"
                    value={新段号}
                    placeholder="段号，留空自动生成 WP-UI-时间戳"
                    onChange={(e) => set新段号(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter') 提交示例段() }}
                  />
                  <button className="primary" onClick={提交示例段}>提交航点段（同窗钉CRC）</button>
                </div>
                <Crc封印表 册={crc册} 可操作 onAct={act} />
              </div>
            )}
          </section>
        )}

        {msg && <p className="msg">{msg}</p>}
      </main>

      <nav className="dock">
        {PAGES.map((p) => (
          <button key={p} className={page === p ? 'on' : ''} onClick={() => setPage(p)}>{p}</button>
        ))}
      </nav>
    </div>
  )
}
