/** 低氧复测工作台专用接口封装：选样发单、领单、回执、接手、结果与销单。 */
import { request } from './client'

// 场景数据结构较宽（嵌套 claim/takeover/result/events），统一用宽松行类型。
export type RetestRow = Record<string, any>

export type WorkbenchSnapshot = {
  ok: boolean
  date: string
  shift: string
  duty_officer: string
  low_do_threshold: number
  slots: RetestRow[]
  pending_samples: RetestRow[]
  sample_records: RetestRow[]
  orders: RetestRow[]
  claim_list: RetestRow[]
  qualified_samplers: RetestRow[]
  staff: RetestRow[]
  takeover_applications: RetestRow[]
  stats: Record<string, number>
}

export type ActionEnvelope = {
  ok: boolean
  message: string
  order?: RetestRow | null
  order_no?: string | null
  [key: string]: any
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) {
    throw new Error(`接口返回 ${response.status}，数据未更新`)
  }
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: Record<string, unknown> | unknown[] = {}): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  const data = (await response.json().catch(() => null)) as T | null
  if (!data) throw new Error('接口未返回有效回执')
  return data
}

const base = '/api/retest'

export const retestApi = {
  workbench(date = '2026-12-05'): Promise<WorkbenchSnapshot> {
    return getJson<WorkbenchSnapshot>(`${base}/workbench?date=${encodeURIComponent(date)}`)
  },
  claimList(): Promise<{ ok: boolean; items: RetestRow[]; total: number }> {
    return getJson(`${base}/claim-list`)
  },
  orderDetail(orderNo: string): Promise<{ ok: boolean; order: RetestRow; eligibility: RetestRow }> {
    return getJson(`${base}/orders/${encodeURIComponent(orderNo)}`)
  },
  eligibility(orderNo: string): Promise<RetestRow> {
    return getJson(`${base}/orders/${encodeURIComponent(orderNo)}/who-can-submit`)
  },
  dispatch(body: Record<string, unknown>): Promise<ActionEnvelope> {
    return postJson(`${base}/dispatch`, body)
  },
  claim(orderNo: string, body: Record<string, unknown> = {}): Promise<ActionEnvelope> {
    return postJson(`${base}/orders/${encodeURIComponent(orderNo)}/claim`, body)
  },
  applyTakeover(orderNo: string, body: Record<string, unknown>): Promise<ActionEnvelope> {
    return postJson(`${base}/orders/${encodeURIComponent(orderNo)}/takeover-apply`, body)
  },
  uploadReceipt(orderNo: string, body: Record<string, unknown>): Promise<ActionEnvelope> {
    return postJson(`${base}/orders/${encodeURIComponent(orderNo)}/receipt`, body)
  },
  handover(orderNo: string, body: Record<string, unknown> = {}): Promise<ActionEnvelope> {
    return postJson(`${base}/orders/${encodeURIComponent(orderNo)}/handover`, body)
  },
  approveTakeover(orderNo: string, body: Record<string, unknown> = {}): Promise<ActionEnvelope> {
    return postJson(`${base}/orders/${encodeURIComponent(orderNo)}/takeover-approve`, body)
  },
  submitResult(orderNo: string, body: Record<string, unknown>): Promise<ActionEnvelope> {
    return postJson(`${base}/orders/${encodeURIComponent(orderNo)}/result`, body)
  },
  close(orderNo: string, body: Record<string, unknown> = {}): Promise<ActionEnvelope> {
    return postJson(`${base}/orders/${encodeURIComponent(orderNo)}/close`, body)
  },
}
