import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, HandoverBoard, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ── 过闸欠费交割 ────────────────────────────────────────────────

export async function loadHandoverBoard(fromShift: string, toShift: string): Promise<HandoverBoard> {
  const query = new URLSearchParams({ from_shift: fromShift, to_shift: toShift }).toString()
  const response = await request(`/api/handover/board?${query}`)
  if (!response.ok) throw new Error('交割看板读取失败')
  return await response.json()
}

export async function registerHandoverPayment(
  values: Record<string, string | number>,
  plan: { toll_fee_id: number; amount: number; shift: string }[],
): Promise<ActionResult> {
  const response = await request('/api/handover/payments', {
    method: 'POST',
    body: JSON.stringify({ values, plan }),
  })
  return await response.json()
}

export async function allocateHandoverPayment(
  paymentId: number,
  payload: { toll_fee_id: number; amount: number; shift: string },
): Promise<ActionResult> {
  const response = await request(`/api/handover/payments/${paymentId}/allocations`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function issueHandoverReceipt(tollFeeId: number): Promise<ActionResult> {
  const response = await request('/api/handover/receipts', {
    method: 'POST',
    body: JSON.stringify({ toll_fee_id: tollFeeId }),
  })
  return await response.json()
}
