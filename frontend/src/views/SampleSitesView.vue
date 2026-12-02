<template>
  <section class="page" data-testid="sample-sites-page">
    <header class="page-head">
      <div>
        <h2>样区切换</h2>
        <p class="page-desc">
          旧库的“南滩”整片普查区域已拆成 S1、S2 两个可独立核实的样区；
          旧报告仍按整片原范围查询，新普查按样区实际工作衔接。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" @click="reload" :disabled="loading">刷新</button>
        <button class="btn primary" type="button" @click="checkpoint" :disabled="busy">
          结束切换并回查
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="notice" class="notice">{{ notice }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">切换状态</span>
        <strong class="stat-value">{{ switchState?.status || '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">迁移服务</span>
        <strong class="stat-value">{{ switchState?.migration_service || '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">旧区整片总数</span>
        <strong class="stat-value">{{ legacy?.total_individuals ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">样区执行数</span>
        <strong class="stat-value">{{ executionCount }}</strong>
      </article>
    </div>

    <div class="panel-row">
      <article class="panel">
        <h3>切换演练</h3>
        <p class="panel-desc">迁移服务中断时，旧入口按应急安排继续受理实际采样。</p>
        <div class="button-row">
          <button class="btn" type="button" @click="run(migrateLegacy, '已迁移旧库样区标识')" :disabled="busy">
            迁移旧库样区标识
          </button>
          <button class="btn" type="button" @click="run(failSwitch, '切换已中断，旧入口应急受理中')" :disabled="busy">
            模拟切换中断
          </button>
          <button class="btn" type="button" @click="run(resumeSwitch, '已重新切换')" :disabled="busy">
            继续切换
          </button>
          <button class="btn" type="button" @click="run(restoreEntrance, '已恢复新入口')" :disabled="busy">
            恢复新入口
          </button>
        </div>
      </article>

      <article class="panel">
        <h3>样区现场</h3>
        <div class="site-chips">
          <button
            v-for="site in sites" :key="site.site_code" class="site-chip"
            :class="{ active: site.site_code === activeSite }" type="button"
            @click="selectSite(site.site_code)"
          >
            {{ site.site_code }} · {{ site.habitat_area }}
          </button>
        </div>
        <p v-if="work" class="panel-desc">
          {{ work.site.note }}
        </p>
      </article>
    </div>

    <article v-if="work" class="panel">
      <h3>{{ work.site.site_code }} 实际工作</h3>
      <p class="panel-desc">
        有效执行凭据：
        <strong>{{ work.effective_credential ? `${work.effective_credential.holder}（${work.effective_credential.credential_code}）` : '暂无' }}</strong>
        ；样区{{ work.has_execution ? '已产生实际采样' : '尚无实际采样' }}，成功凭据只能保留一份。
      </p>

      <div class="button-row">
        <button class="btn" type="button" @click="doLegacyReceipt" :disabled="busy">
          旧入口受理原单实际采样（7只）
        </button>
        <button class="btn" type="button" @click="doLegacyReservation" :disabled="busy">
          旧入口只收预约
        </button>
        <button class="btn" type="button" @click="doCredential" :disabled="busy">
          新入口提交乙的接续凭据
        </button>
        <button class="btn" type="button" @click="doConfirm" :disabled="busy">
          用原采样单确认结果
        </button>
        <button class="btn" type="button" @click="doExecute" :disabled="busy">
          新入口执行样区
        </button>
      </div>

      <h4>谁可以继续完成普查</h4>
      <ul class="plain-list">
        <li v-for="(item, index) in work.can_continue" :key="`c-${index}`">
          <span v-if="item.holder"><strong>{{ item.holder }}</strong>（{{ item.credential_code }}）</span>
          <span v-else>无人持有有效凭据</span>
          — {{ item.action }}
        </li>
      </ul>

      <h4>尚无有效凭据的原申请</h4>
      <ul v-if="work.next_steps.length" class="plain-list">
        <li v-for="(step, index) in work.next_steps" :key="`s-${index}`">
          {{ step.form_code || step.credential_code }} · {{ step.applicant || '—' }} — {{ step.advice }}
        </li>
      </ul>
      <p v-else class="panel-desc">没有待处理的原申请。</p>

      <h4>样区采样单</h4>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr><th>采样单</th><th>入口</th><th>申请人</th><th>状态</th><th>实际观察</th><th>凭据</th></tr>
        </thead>
        <tbody>
          <tr v-for="form in work.forms" :key="form.form_code">
            <td>{{ form.form_code }}</td>
            <td>{{ form.entrance === 'old' ? '旧入口' : '新入口' }}</td>
            <td>{{ form.applicant }}</td>
            <td>{{ form.form_status }}</td>
            <td>{{ form.observed_count ?? '—' }}</td>
            <td>{{ form.credential_code || '—' }}</td>
          </tr>
          <tr v-if="!work.forms.length"><td colspan="6" class="empty-state">该样区还没有采样单</td></tr>
        </tbody>
      </table></div>
    </article>

    <article v-if="legacy" class="panel">
      <h3>存量报告（整片原区域）</h3>
      <p class="panel-desc">
        {{ legacy.note }}；该旧区文本对应样区
        {{ Object.values(legacy.sites_by_old_area).flat().join('、') || '—' }}。
      </p>
      <div class="table-scroll"><table class="data-table">
        <thead><tr><th>记录</th><th>普查区域</th><th>目击数量</th><th>样区编号</th><th>迁移状态</th></tr></thead>
        <tbody>
          <tr v-for="row in legacy.items" :key="String(row.id)">
            <td>#{{ row.id }}</td>
            <td>{{ row['普查区域'] }}</td>
            <td>{{ row['目击数量'] }}</td>
            <td>{{ row['样区编号'] || '—' }}</td>
            <td>{{ row['迁移状态'] }}</td>
          </tr>
        </tbody>
      </table></div>
      <p class="panel-desc">
        整片区合计 {{ legacy.total_individuals }} 只；自动分配：
        {{ legacy.auto_assigned_to_sites ? '是' : '否' }}；样区单独计
        {{ formatTotals(legacy.site_totals) }}。
      </p>
    </article>

    <article class="panel">
      <h3>切换记录</h3>
      <ol class="history-list">
        <li v-for="(item, index) in switchState?.history || []" :key="index">
          <span class="history-time">{{ item.at }}</span> {{ item.event }}
        </li>
      </ol>
    </article>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  checkpointSwitch,
  confirmForm,
  executeSite,
  failSwitch,
  getLegacyCensus,
  getSites,
  getSiteWork,
  getSwitch,
  legacyReservation,
  legacySamplingReceipt,
  migrateLegacy,
  restoreEntrance,
  resumeSwitch,
  submitCredential,
  type LegacyCensus,
  type SampleSite,
  type SiteWork,
  type SwitchState,
} from '@/api/sample-site'

const sites = ref<SampleSite[]>([])
const work = ref<SiteWork | null>(null)
const legacy = ref<LegacyCensus | null>(null)
const switchState = ref<SwitchState | null>(null)
const activeSite = ref('S1')
const loading = ref(false)
const busy = ref(false)
const errorMessage = ref('')
const notice = ref('')

const executionCount = computed(() => (work.value?.has_execution ? 1 : 0))
const formCode = computed(() => work.value?.forms[0]?.form_code ?? 'SF-S1-001')
const applicant = computed(() => work.value?.forms[0]?.applicant ?? '甲')
const habitatId = computed(() => work.value?.site.habitat_survey_id ?? 8)

function formatTotals(totals: Record<string, number>): string {
  const entries = Object.entries(totals)
  return entries.length ? entries.map(([code, count]) => `${code} ${count} 只`).join('、') : '暂无'
}

async function loadWork() {
  if (!activeSite.value) return
  work.value = await getSiteWork(activeSite.value)
}

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    const [sitePayload, switchPayload, legacyPayload] = await Promise.all([
      getSites(), getSwitch(), getLegacyCensus(),
    ])
    sites.value = sitePayload.items
    switchState.value = switchPayload.status
    legacy.value = legacyPayload
    if (!sites.value.some((site) => site.site_code === activeSite.value)) {
      activeSite.value = sites.value[0]?.site_code ?? ''
    }
    await loadWork()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '样区数据读取失败'
  } finally {
    loading.value = false
  }
}

async function selectSite(code: string) {
  activeSite.value = code
  await reload()
}

async function run(action: () => Promise<unknown>, message: string) {
  busy.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    await action()
    notice.value = message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busy.value = false
  }
}

async function doLegacyReceipt() {
  await run(
    () => legacySamplingReceipt(formCode.value, applicant.value, 7),
    '旧入口已受理原采样单的实际采样',
  )
}

async function doLegacyReservation() {
  await run(
    () => legacyReservation(formCode.value, applicant.value),
    '旧入口只收下预约，尚无采样受理',
  )
}

async function doCredential() {
  await run(
    () => submitCredential(activeSite.value, '乙', habitatId.value, formCode.value),
    '已提交乙的接续凭据',
  )
}

async function doConfirm() {
  await run(
    () => confirmForm(formCode.value),
    '已用原采样单确认结果',
  )
}

async function doExecute() {
  await run(
    () => executeSite(activeSite.value, '乙', 9),
    '新入口执行样区',
  )
}

async function checkpoint() {
  await run(checkpointSwitch, '结束切换：历史记录和样区凭据均可回查')
}

onMounted(reload)
</script>

<style scoped>
.panel-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }
.panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  margin: 14px 0;
}
.panel h3 { margin: 0 0 8px; }
.panel h4 { margin: 16px 0 8px; }
.panel-desc { color: var(--muted); font-size: 13px; margin: 4px 0; }
.button-row { display: flex; flex-wrap: wrap; gap: 8px; }
.notice { background: #ecfdf3; border: 1px solid #bbf7d0; color: #166534; padding: 8px 12px; border-radius: 8px; }
.site-chips { display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0; }
.site-chip {
  border: 1px solid var(--border);
  background: #f8fafc;
  border-radius: 999px;
  padding: 6px 12px;
  cursor: pointer;
}
.site-chip.active { background: #dce9cc; border-color: #708c70; font-weight: 600; }
.plain-list { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.8; }
.history-list { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.8; }
.history-time { color: var(--muted); font-family: monospace; margin-right: 6px; }
</style>
