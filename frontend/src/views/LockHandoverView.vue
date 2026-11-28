<template>
  <section class="page" data-module="lock_handover">
    <header class="page-head">
      <div>
        <h2>过闸欠费交割看板</h2>
        <p class="page-desc">
          财务处理合并来款、分摊抵扣并发出船闸验费回执；向下一班交割已到账与未核清票据。
        </p>
      </div>
      <div class="page-actions">
        <label class="shift-picker">
          交班
          <select v-model="fromShift" data-testid="from-shift" @change="reload">
            <option v-for="shift in SHIFTS" :key="shift" :value="shift">{{ shift }}</option>
          </select>
        </label>
        <label class="shift-picker">
          接班
          <select v-model="toShift" data-testid="to-shift" @change="reload">
            <option v-for="shift in SHIFTS" :key="shift" :value="shift">{{ shift }}</option>
          </select>
        </label>
        <button class="btn" data-testid="reload" type="button" @click="reload">刷新看板</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">本班到账合计</span>
        <strong class="stat-value">{{ fmt(totals.received) }} 元</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已分摊抵扣</span>
        <strong class="stat-value">{{ fmt(totals.allocated) }} 元</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">未分摊余额</span>
        <strong class="stat-value">{{ fmt(totals.balance) }} 元</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">移交{{ board?.to_shift ?? '下一班' }}金额</span>
        <strong class="stat-value">{{ fmt(totals.carried_to_next) }} 元</strong>
      </article>
    </div>

    <p v-if="message" class="ok-text" data-testid="board-message">{{ message }}</p>
    <p v-if="errorMessage" class="error-text" data-testid="board-error">{{ errorMessage }}</p>

    <h3 class="section-title ok">可验费的船（已出票且缴清）</h3>
    <table class="data-table">
      <thead>
        <tr><th>航次</th><th>船名</th><th>收费票</th><th>应缴</th><th>实缴</th><th>验费回执</th><th>操作</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in board?.verifiable ?? []" :key="row.toll_fee_id" data-testid="verifiable-row">
          <td>{{ row.航次编号 }}</td>
          <td>{{ row.船名 }}</td>
          <td>#{{ row.toll_fee_id }} {{ row.登记编号 }}</td>
          <td>{{ fmt(row.amount) }} 元</td>
          <td>{{ fmt(row.paid) }} 元</td>
          <td>{{ row.回执编号 ?? '未开出' }}</td>
          <td class="row-actions">
            <button
              v-if="!row.receipt_id"
              class="link"
              type="button"
              :data-testid="`issue-${row.toll_fee_id}`"
              @click="issueReceipt(row.toll_fee_id)"
            >开验费回执</button>
            <span v-else>已验讫</span>
          </td>
        </tr>
        <tr v-if="!board?.verifiable?.length">
          <td colspan="7" class="empty-state">本班没有可验费的船</td>
        </tr>
      </tbody>
    </table>

    <h3 class="section-title warn">需要补款的船</h3>
    <table class="data-table">
      <thead>
        <tr><th>航次</th><th>船名</th><th>收费票</th><th>班次</th><th>应缴</th><th>已到账</th><th>待补</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in board?.needs_supplement ?? []" :key="row.toll_fee_id" data-testid="supplement-row">
          <td>{{ row.航次编号 }}</td>
          <td>{{ row.船名 }}</td>
          <td>#{{ row.toll_fee_id }} {{ row.登记编号 }}（{{ row.ticket_status }}）</td>
          <td>{{ row.所属班次 }}</td>
          <td>{{ fmt(row.amount) }} 元</td>
          <td>{{ fmt(row.paid) }} 元</td>
          <td>{{ fmt(row.shortfall) }} 元</td>
        </tr>
        <tr v-if="!board?.needs_supplement?.length">
          <td colspan="7" class="empty-state">没有待补款的船</td>
        </tr>
      </tbody>
    </table>

    <h3 class="section-title hold">仍在复核</h3>
    <table class="data-table">
      <thead>
        <tr><th>类型</th><th>单号</th><th>说明</th><th>金额</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in board?.under_review ?? []" :key="`t-${row.toll_fee_id}`" data-testid="review-row">
          <td>收费票未出</td>
          <td>#{{ row.toll_fee_id }} {{ row.登记编号 }}</td>
          <td>{{ row.船名 }} {{ row.航次编号 }}：款已缴足 {{ fmt(row.paid) }} 元，等出票</td>
          <td>{{ fmt(row.amount) }} 元</td>
        </tr>
        <tr v-for="row in board?.review_payments ?? []" :key="`p-${row.id}`" data-testid="review-row">
          <td>来款未分摊完</td>
          <td>{{ row.来款编号 }}</td>
          <td>{{ row.付款方 }}（{{ row.所属班次 }}）：已分摊 {{ fmt(row.allocated) }} 元</td>
          <td>余额 {{ fmt(row.balance) }} 元</td>
        </tr>
        <tr v-if="!board?.under_review?.length && !board?.review_payments?.length">
          <td colspan="4" class="empty-state">没有复核中的票据或来款</td>
        </tr>
      </tbody>
    </table>

    <h3 class="section-title">移交{{ board?.to_shift ?? '下一班' }}时可查的金额</h3>
    <table class="data-table">
      <thead>
        <tr><th>航次</th><th>船名</th><th>收费票</th><th>预计应缴</th><th>已挂账</th><th>待补</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in board?.carry_over ?? []" :key="row.toll_fee_id" data-testid="carry-row">
          <td>{{ row.航次编号 }}</td>
          <td>{{ row.船名 }}</td>
          <td>#{{ row.toll_fee_id }} {{ row.登记编号 }}（{{ row.ticket_status }}）</td>
          <td>{{ fmt(row.amount) }} 元</td>
          <td>{{ fmt(row.paid) }} 元</td>
          <td>{{ fmt(row.shortfall) }} 元</td>
        </tr>
        <tr v-if="!board?.carry_over?.length">
          <td colspan="6" class="empty-state">下一班没有待核清的票据</td>
        </tr>
      </tbody>
    </table>

    <h3 class="section-title">来款台账</h3>
    <table class="data-table">
      <thead>
        <tr><th>来款编号</th><th>付款方</th><th>班次</th><th>到账</th><th>已分摊</th><th>余额</th><th>状态</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in board?.payments ?? []" :key="row.id" data-testid="payment-row">
          <td>{{ row.来款编号 }}</td>
          <td>{{ row.付款方 }}</td>
          <td>{{ row.所属班次 }}</td>
          <td>{{ fmt(row.amount) }} 元</td>
          <td>{{ fmt(row.allocated) }} 元</td>
          <td>{{ fmt(row.balance) }} 元</td>
          <td>{{ row.status }}</td>
        </tr>
        <tr v-if="!board?.payments?.length">
          <td colspan="7" class="empty-state">还没有来款记录</td>
        </tr>
      </tbody>
    </table>

    <h3 class="section-title">财务操作</h3>
    <div class="ops-grid">
      <form class="ops-card" data-testid="payment-form" @submit.prevent="submitPayment">
        <h4>登记合并来款</h4>
        <label class="create-field"><span>来款编号</span><input v-model="paymentForm.来款编号" required /></label>
        <label class="create-field"><span>付款方</span><input v-model="paymentForm.付款方" required /></label>
        <label class="create-field"><span>到账金额</span><input v-model="paymentForm.到账金额" required type="number" min="0.01" step="0.01" /></label>
        <label class="create-field"><span>到账时间</span><input v-model="paymentForm.到账时间" placeholder="2026-11-28 11:20" /></label>
        <label class="create-field">
          <span>所属班次</span>
          <select v-model="paymentForm.所属班次">
            <option v-for="shift in SHIFTS" :key="shift" :value="shift">{{ shift }}</option>
          </select>
        </label>
        <div v-for="(item, index) in paymentForm.plan" :key="index" class="plan-row">
          <input v-model="item.toll_fee_id" placeholder="收费票ID" type="number" required />
          <input v-model="item.amount" placeholder="分摊金额" type="number" min="0.01" step="0.01" required />
          <select v-model="item.shift">
            <option v-for="shift in SHIFTS" :key="shift" :value="shift">{{ shift }}</option>
          </select>
          <button class="btn ghost" type="button" @click="paymentForm.plan.splice(index, 1)">移除</button>
        </div>
        <div class="page-actions">
          <button class="btn ghost" type="button" @click="addPlanRow">加分摊行</button>
          <button class="btn primary" data-testid="submit-payment" type="submit">登记来款</button>
        </div>
      </form>

      <form class="ops-card" data-testid="allocate-form" @submit.prevent="submitAllocate">
        <h4>分摊抵扣</h4>
        <label class="create-field">
          <span>来款</span>
          <select v-model="allocateForm.payment_id" required>
            <option value="" disabled>选择来款</option>
            <option v-for="row in board?.payments ?? []" :key="row.id" :value="String(row.id)">
              {{ row.来款编号 }}（余额 {{ fmt(row.balance) }} 元）
            </option>
          </select>
        </label>
        <label class="create-field"><span>收费票ID</span><input v-model="allocateForm.toll_fee_id" required type="number" /></label>
        <label class="create-field"><span>分摊金额</span><input v-model="allocateForm.amount" required type="number" min="0.01" step="0.01" /></label>
        <label class="create-field">
          <span>抵扣班次</span>
          <select v-model="allocateForm.shift">
            <option v-for="shift in SHIFTS" :key="shift" :value="shift">{{ shift }}</option>
          </select>
        </label>
        <div class="page-actions">
          <button class="btn primary" data-testid="submit-allocate" type="submit">分摊入账</button>
        </div>
      </form>
    </div>

    <h3 class="section-title">船闸验费回执</h3>
    <table class="data-table">
      <thead>
        <tr><th>回执编号</th><th>收费票</th><th>航次</th><th>金额</th><th>开出班次</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in board?.receipts ?? []" :key="row.id" data-testid="receipt-row">
          <td>{{ row.回执编号 }}</td>
          <td>#{{ row.toll_fee_id }}</td>
          <td>航次 #{{ row.voyage_id }}</td>
          <td>{{ fmt(row.金额) }} 元</td>
          <td>{{ row.开出班次 }}</td>
        </tr>
        <tr v-if="!board?.receipts?.length">
          <td colspan="5" class="empty-state">还没有开出验费回执</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  allocateHandoverPayment,
  issueHandoverReceipt,
  loadHandoverBoard,
  registerHandoverPayment,
} from '@/api/backend-service'
import type { HandoverBoard } from '@/data/types'

const SHIFTS = ['早班', '中班', '夜班']

const fromShift = ref('早班')
const toShift = ref('中班')
const board = ref<HandoverBoard | null>(null)
const message = ref('')
const errorMessage = ref('')

const totals = computed(() => board.value?.totals ?? {
  received: 0, allocated: 0, balance: 0, carried_to_next: 0,
})

const paymentForm = ref({
  来款编号: '',
  付款方: '',
  到账金额: '',
  到账时间: '',
  所属班次: '早班',
  plan: [] as { toll_fee_id: string; amount: string; shift: string }[],
})

const allocateForm = ref({
  payment_id: '',
  toll_fee_id: '',
  amount: '',
  shift: '中班',
})

function fmt(value: unknown): string {
  const num = Number(value ?? 0)
  return Number.isInteger(num) ? String(num) : num.toFixed(2)
}

function addPlanRow() {
  paymentForm.value.plan.push({ toll_fee_id: '', amount: '', shift: paymentForm.value.所属班次 })
}

async function run(action: () => Promise<{ ok: boolean; message: string }>) {
  message.value = ''
  errorMessage.value = ''
  try {
    const result = await action()
    if (!result.ok) throw new Error(result.message)
    message.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function submitPayment() {
  const form = paymentForm.value
  await run(() => registerHandoverPayment(
    {
      来款编号: form.来款编号,
      付款方: form.付款方,
      到账金额: Number(form.到账金额),
      到账时间: form.到账时间,
      所属班次: form.所属班次,
    },
    form.plan.map((item) => ({
      toll_fee_id: Number(item.toll_fee_id),
      amount: Number(item.amount),
      shift: item.shift,
    })),
  ))
}

async function submitAllocate() {
  const form = allocateForm.value
  await run(() => allocateHandoverPayment(Number(form.payment_id), {
    toll_fee_id: Number(form.toll_fee_id),
    amount: Number(form.amount),
    shift: form.shift,
  }))
}

async function issueReceipt(tollFeeId: number) {
  await run(() => issueHandoverReceipt(tollFeeId))
}

async function reload() {
  try {
    board.value = await loadHandoverBoard(fromShift.value, toShift.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '交割看板读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.section-title { margin: 18px 0 8px; font-size: 15px; }
.section-title.ok { color: #027a48; }
.section-title.warn { color: #b42318; }
.section-title.hold { color: #b54708; }
.shift-picker { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; }
.ops-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }
.ops-card { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; }
.ops-card h4 { margin: 0 0 10px; }
.create-field { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; font-size: 13px; }
.create-field span { width: 64px; color: var(--muted); }
.create-field input, .create-field select, .shift-picker select { flex: 1; border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; }
.plan-row { display: flex; gap: 6px; margin-bottom: 6px; }
.plan-row input { width: 110px; border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; }
.ok-text { color: #027a48; }
</style>
