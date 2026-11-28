/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 过闸欠费交割看板：船舶行（可验费/需补款/复核中/移交下一班共用）。 */
export type HandoverShipRow = {
  toll_fee_id: number
  登记编号: string
  voyage_id: number | null
  航次编号: string
  船名: string
  所属班次: string
  ticket_status: string
  amount: number
  paid: number
  shortfall: number
  receipt_id: number | null
  回执编号: string | null
}

export type HandoverPaymentRow = {
  id: number
  来款编号: string
  付款方: string
  所属班次: string
  status: string
  amount: number
  allocated: number
  balance: number
}

export type HandoverBoard = {
  from_shift: string
  to_shift: string
  verifiable: HandoverShipRow[]
  needs_supplement: HandoverShipRow[]
  under_review: HandoverShipRow[]
  payments: HandoverPaymentRow[]
  review_payments: HandoverPaymentRow[]
  carry_over: HandoverShipRow[]
  receipts: EntryRow[]
  totals: { received: number; allocated: number; balance: number; carried_to_next: number }
}
