<template>
  <section class="page retest-page" data-testid="retest-workbench" data-module="low_oxygen_retest">
    <header class="page-head">
      <div>
        <h2>低氧复测工作台</h2>
        <p class="page-desc">
          值班员从水质异常记录选样发起低氧复测，取得巡塘复测单号；发单同步巡塘领单清单，
          离线回执回传、岸上接手与班末凭回执销单全程按同一复测单闭环。
        </p>
      </div>
      <div class="page-actions">
        <span class="shift-tag" data-testid="shift-tag">{{ wb?.date }} {{ wb?.shift }} · {{ wb?.duty_officer }}</span>
        <button class="btn" data-testid="refresh-workbench" type="button" :disabled="loading" @click="reload">
          {{ loading ? '加载中…' : '刷新工作台' }}
        </button>
      </div>
    </header>

    <p v-if="loadError" class="error-text" role="alert" data-testid="load-error">{{ loadError }}</p>

    <div class="rule-hints" data-testid="rule-hints">
      <span class="rule-chip">点位 / 采样时间 / 低氧读数逐项列示</span>
      <span class="rule-chip warn">06:15 正常补录不能顶替 06:20 的 E7 异常</span>
      <span class="rule-chip">断线重试只认领与原样本关联的同一复测单号</span>
      <span class="rule-chip">原人已取样则禁止改派岸上重复取样</span>
      <span class="rule-chip">班末只按本单本点位现场回执关闭</span>
    </div>

    <div v-if="notice" class="notice" :class="notice.kind" role="status" data-testid="workflow-message">
      {{ notice.text }}
      <button class="notice-close" type="button" aria-label="关闭提示" @click="notice = null">×</button>
    </div>

    <div class="stat-row" data-testid="retest-stats">
      <article class="stat-card">
        <span class="stat-label">待办低氧样本</span>
        <strong class="stat-value" data-testid="stat-pending-samples">{{ wb?.stats.pending_samples ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">进行中复测单</span>
        <strong class="stat-value" data-testid="stat-active-orders">{{ wb?.stats.active_orders ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已有明确经办人</span>
        <strong class="stat-value" data-testid="stat-claimed-orders">{{ wb?.stats.claimed_orders ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">签领回执待传回</span>
        <strong class="stat-value" data-testid="stat-pending-receipts">{{ wb?.stats.pending_receipts ?? '—' }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">班末已关闭</span>
        <strong class="stat-value" data-testid="stat-closed-orders">{{ wb?.stats.closed_orders ?? '—' }}</strong>
      </article>
    </div>

    <!-- ① 待办样本 + 复测时段 -->
    <div class="board-grid">
      <section class="panel" data-testid="sample-panel">
        <h3 class="panel-title">① 未办样本（选样发起复测）</h3>
        <div class="table-scroll">
          <table class="data-table" data-testid="sample-table">
            <thead>
              <tr>
                <th class="col-check">
                  <input
                    type="checkbox"
                    data-testid="select-all-pending"
                    :checked="allPendingChecked"
                    @change="toggleAllPending(($event.target as HTMLInputElement).checked)"
                    aria-label="全选待办样本"
                  />
                </th>
                <th>点位</th>
                <th>采样时间</th>
                <th>低氧读数</th>
                <th>记录 / 关联</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="s in sampleRecords"
                :key="String(s.sample_id)"
                :data-testid="`sample-row-${s.sample_id}`"
                :data-selectable="String(s.selectable)"
                :class="{ 'row-supplement': s.supplement, 'row-linked': !!s.linked_order_no }"
              >
                <td class="col-check">
                  <input
                    v-if="s.selectable"
                    type="checkbox"
                    :data-testid="`sample-check-${s.sample_id}`"
                    :checked="isChecked(s.sample_id)"
                    @change="toggleSample(s.sample_id)"
                    :aria-label="`选择样本 ${s.点位} ${s.采样时间}`"
                  />
                  <span v-else class="muted-text">—</span>
                </td>
                <td>
                  <strong>{{ s.点位 }}</strong>
                  <div class="cell-sub">{{ s.point_code }} · {{ s.检测员 }}</div>
                </td>
                <td data-testid="sample-time">{{ s.采样时间 }}</td>
                <td>
                  <span class="do-reading" :class="{ abnormal: s.abnormal }" data-testid="sample-do">
                    {{ s.低氧读数 ?? '—' }}
                  </span>
                </td>
                <td>
                  <span v-if="s.supplement" class="badge badge-supplement" data-testid="supplement-badge">
                    {{ s.记录类型 || '迟到补录' }} · 正常
                  </span>
                  <span v-else-if="s.abnormal" class="badge badge-abnormal">低氧异常</span>
                  <span v-else class="badge badge-normal">正常</span>
                  <div v-if="s.linked_order_no" class="cell-sub">
                    已发单：
                    <button class="link" type="button" :data-testid="`goto-order-${s.linked_order_no}`" @click="selectOrder(s.linked_order_no)">
                      {{ s.linked_order_no }}
                    </button>
                    <span class="muted-text">（{{ s.linked_status }}）</span>
                  </div>
                  <div v-if="s.supplement" class="cell-sub rule-note">补录样本不能顶掉 06:20 异常</div>
                </td>
                <td>
                  <button
                    v-if="s.linked_order_no"
                    class="link"
                    type="button"
                    :data-testid="`sample-open-${s.sample_id}`"
                    @click="selectOrder(s.linked_order_no)"
                  >查看复测单</button>
                  <span v-else-if="!s.selectable" class="muted-text">不可发起</span>
                  <span v-else class="muted-text">勾选后发起</span>
                </td>
              </tr>
              <tr v-if="!sampleRecords.length">
                <td colspan="6" class="empty-state">当日暂无水质样本</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="dispatch-bar" data-testid="dispatch-bar">
          <label class="slot-pick">
            <span>复测时段</span>
            <select v-model="chosenSlot" data-testid="slot-select">
              <option v-for="slot in slots" :key="slot.time" :value="slot.time">
                {{ slot.label }}（已发 {{ slot.dispatched }}）
              </option>
            </select>
          </label>
          <button
            class="btn primary"
            data-testid="dispatch-btn"
            type="button"
            aria-label="发起低氧复测"
            :disabled="dispatchBusy || !checkedSamples.length"
            @click="dispatch(false)"
          >
            {{ dispatchBusy ? '发单中…' : `发起复测（已选 ${checkedSamples.length} 个低氧样本）` }}
          </button>
          <button
            v-if="lastDispatchItems.length"
            class="btn ghost"
            data-testid="dispatch-retry-btn"
            type="button"
            :disabled="dispatchBusy"
            @click="dispatch(true)"
          >断线重试（返回原单）</button>
        </div>

        <div v-if="dispatchResults.length" class="dispatch-result" data-testid="dispatch-result">
          <p v-for="(r, i) in dispatchResults" :key="i" class="dispatch-line">
            <span class="badge" :class="r.created ? 'badge-created' : 'badge-idempotent'">
              {{ r.created ? '新单' : '原单' }}
            </span>
            <span data-testid="dispatch-order-no">{{ r.order_no }}</span>
            <span class="muted-text">{{ r.message }}</span>
          </p>
        </div>
      </section>

      <section class="panel" data-testid="slot-panel">
        <h3 class="panel-title">复测时段</h3>
        <ul class="slot-list" data-testid="slot-list">
          <li v-for="slot in slots" :key="slot.time" :class="{ active: chosenSlot === slot.time }">
            <label>
              <input v-model="chosenSlot" type="radio" name="retest-slot" :value="slot.time" :data-testid="`slot-radio-${slot.time}`" />
              <span class="slot-time">{{ slot.time }}</span>
              <span class="slot-meta">{{ slot.label }} · 容量 {{ slot.capacity }} · 已派 {{ slot.dispatched }}</span>
            </label>
          </li>
        </ul>
        <p class="panel-hint">
          早班 E7 的 06:20 低氧样本按约 <strong>07:00</strong> 复测；时段与样本采样时间就近匹配，
          发单后时段同步到巡塘领单清单。
        </p>
        <div class="scenario-card" data-testid="scenario-card">
          <h4>今日 E7 场景</h4>
          <dl>
            <dt>06:20 样本</dt><dd>东区E7 · 溶解氧 <strong class="danger">2.6mg/L</strong>（异常）</dd>
            <dt>06:15 补录</dt><dd>东区E7 · 溶解氧 6.4mg/L（正常，迟到补录）</dd>
            <dt>07:00 复测单</dt><dd><button class="link" type="button" data-testid="scenario-open-e7" @click="selectOrder(E7_ORDER_NO)">{{ E7_ORDER_NO }}</button></dd>
            <dt>原领单人</dt><dd>黄志强（船上离线签领，回执待传回）</dd>
            <dt>岸上接手</dt><dd>周洋（合格采样员，申请中）</dd>
            <dt>现场目标读数</dt><dd>3.8mg/L（按 E7 单号登记）</dd>
          </dl>
        </div>
      </section>
    </div>

    <!-- ② 巡塘领单清单 -->
    <section class="panel" data-testid="claim-panel">
      <h3 class="panel-title">② 巡塘领单清单（发单结果同步）</h3>
      <div class="claim-toolbar">
        <label class="inline-field">
          <span>领单人（在线领取用）</span>
          <input v-model="claimerName" data-testid="claimer-input" placeholder="巡塘员姓名" />
        </label>
        <span class="muted-text">离线签领的 E7 任务已有明确经办人；重复领取只返回原单。</span>
      </div>
      <div class="table-scroll">
        <table class="data-table" data-testid="claim-list-table">
          <thead>
            <tr>
              <th>复测单号</th><th>点位</th><th>计划时段</th><th>领单状态</th>
              <th>领单人 / 方式</th><th>签领回执编号</th><th>实办时间</th><th>实际取样状态</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in claimList" :key="String(c.order_id)" :data-testid="`claim-row-${c.复测单号}`">
              <td><button class="link" type="button" @click="selectOrder(c.复测单号)">{{ c.复测单号 }}</button></td>
              <td>{{ c.点位 }}</td>
              <td>{{ c.time || c.复测时段 }}</td>
              <td><span class="badge" :class="claimStatusClass(c.领单状态)">{{ c.领单状态 }}</span></td>
              <td>
                <template v-if="c.领单人">
                  <strong data-testid="claim-claimer">{{ c.领单人 }}</strong>
                  <div class="cell-sub">{{ c.领单方式 || '在线领取' }} · {{ c.领单时间 }}</div>
                </template>
                <span v-else class="muted-text">待领取</span>
              </td>
              <td>
                <span v-if="c.签领回执编号" data-testid="claim-receipt-no">{{ c.签领回执编号 }}</span>
                <span v-else class="badge badge-pending" data-testid="claim-receipt-pending">回执待传回</span>
              </td>
              <td>{{ c.实办时间 || '—' }}</td>
              <td>
                <span v-if="c.实际取样状态" :class="samplingStatusClass(c.实际取样状态)" data-testid="claim-sampling-status">
                  {{ c.实际取样状态 }}
                </span>
                <span v-else class="muted-text">未传回</span>
              </td>
              <td class="row-actions">
                <button
                  v-if="!c.领单人"
                  class="link"
                  type="button"
                  :data-testid="`claim-btn-${c.复测单号}`"
                  @click="claimFromList(c.复测单号)"
                >领取任务</button>
                <button class="link" type="button" :data-testid="`claim-open-${c.复测单号}`" @click="selectOrder(c.复测单号)">
                  处理复测单
                </button>
              </td>
            </tr>
            <tr v-if="!claimList.length">
              <td colspan="9" class="empty-state">领单清单暂无任务</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ③ 复测单列表 -->
    <section class="panel" data-testid="order-panel">
      <h3 class="panel-title">③ 复测单台账</h3>
      <div class="table-scroll">
        <table class="data-table" data-testid="order-table">
          <thead>
            <tr>
              <th>复测单号</th><th>点位</th><th>原始样本（时间 / 低氧读数）</th><th>复测时段</th>
              <th>状态</th><th>当前经办人</th><th>接手</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="o in orders"
              :key="String(o.id)"
              :data-testid="`order-row-${o.id}`"
              :class="{ 'order-selected': o.复测单号 === selectedNo }"
            >
              <td><strong data-testid="order-no-cell">{{ o.复测单号 }}</strong></td>
              <td>{{ o.点位 }}</td>
              <td>
                {{ o.原始采样时间 }}
                <span class="do-reading abnormal">{{ o.原始低氧读数 }}</span>
              </td>
              <td>{{ o.复测时段 }}</td>
              <td><span class="badge" :class="orderStatusClass(o.status)" data-testid="order-status-cell">{{ o.status }}</span></td>
              <td>
                <span data-testid="order-handler-cell">{{ o.handler || o.经办人 || '待明确' }}</span>
                <div class="cell-sub">{{ o.handler_source || '' }}</div>
              </td>
              <td>
                <span v-if="o.transfer" class="badge badge-transfer">已改派 {{ o.transfer.to }}</span>
                <span v-else-if="(o.takeover_applications || []).some((a: RetestRow) => a.status === '申请中')" class="badge badge-pending">
                  接手申请中
                </span>
                <span v-else class="muted-text">—</span>
              </td>
              <td>
                <button
                  class="link"
                  type="button"
                  :data-testid="`open-order-${o.id}`"
                  @click="selectOrder(o.复测单号)"
                >打开处理台</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ④ 复测单处理台 -->
    <section v-if="selectedOrder" class="panel detail-panel" data-testid="order-detail">
      <header class="detail-head">
        <div>
          <h3 class="panel-title">④ 复测单处理台 · <span data-testid="detail-order-no">{{ selectedOrder.复测单号 }}</span></h3>
          <p class="cell-sub">
            {{ selectedOrder.点位 }}（{{ selectedOrder.点位编码 }}） · 原始样本 {{ selectedOrder.原始采样时间 }}
            低氧读数 {{ selectedOrder.原始低氧读数 }} · 计划复测 {{ selectedOrder.复测时段 }} · 来源水质记录 #{{ selectedOrder.来源样本id }}
          </p>
        </div>
        <span class="badge" :class="orderStatusClass(selectedOrder.status)" data-testid="detail-status">{{ selectedOrder.status }}</span>
      </header>

      <div class="handler-bar" data-testid="current-handler">
        <span class="handler-label">当前明确经办人：</span>
        <strong data-testid="detail-handler-name">{{ selectedOrder.handler || selectedOrder.经办人 || '（待领取）' }}</strong>
        <span class="muted-text">{{ selectedOrder.handler_source || '' }}</span>
        <button
          v-if="!selectedOrder.handler && !selectedOrder.经办人"
          class="btn primary"
          type="button"
          data-testid="detail-claim-btn"
          :disabled="!!detailBusy"
          @click="claimSelected"
        >领取本单（{{ claimerName || '巡塘值班员' }}）</button>
      </div>

      <div v-if="detailNotice" class="notice inline" :class="detailNotice.kind" data-testid="detail-message">
        {{ detailNotice.text }}
      </div>

      <!-- 可提交人判定 -->
      <div class="eligibility-box" data-testid="eligibility-box">
        <div class="eligibility-head">
          <h4>谁现在可提交现场 3.8mg/L</h4>
          <button class="btn" type="button" data-testid="eligibility-btn" :disabled="detailBusy === 'eligibility'" @click="refreshEligibility">
            查询谁现在可提交 3.8mg/L
          </button>
        </div>
        <div v-if="eligibility" class="eligibility-result" data-testid="eligibility-result">
          <p>
            授权提交人：
            <strong class="authorized-name" data-testid="authorized-submitter">
              {{ eligibility.authorized_submitter?.name || '（无）' }}
            </strong>
            <span class="badge" :class="eligibility.can_shore_submit ? 'badge-created' : 'badge-normal'">
              {{ eligibility.authorized_submitter?.role }}
            </span>
          </p>
          <p class="eligibility-reason" data-testid="eligibility-reason">{{ eligibility.reason }}</p>
          <div class="eligibility-meta">
            <span>取样状态：<b data-testid="eligibility-sampling">{{ eligibility.sampling_status }}</b></span>
            <span>回执编号：<b>{{ eligibility.receipt_no || '未传回' }}</b></span>
            <span>已交还：<b>{{ eligibility.handed_over ? '是' : '否' }}</b></span>
            <span>原领单人：<b>{{ eligibility.original_claimer || '—' }}</b></span>
            <span>岸上申请人：<b>{{ eligibility.shore_applicant || '—' }}</b></span>
          </div>
        </div>
        <p v-else class="muted-text">点击查询，系统按回执与取样状态判定当前可提交人。</p>
      </div>

      <div class="workflow-grid">
        <!-- 接手申请 -->
        <div class="work-card" data-testid="takeover-card">
          <h4>岸上采样员申请接手</h4>
          <label class="field">
            <span>合格采样员</span>
            <select v-model="applicantName" data-testid="applicant-select">
              <option v-for="s in samplers" :key="String(s.id)" :value="s.姓名">
                {{ s.姓名 }}（{{ s.资质编号 }} · {{ s.位置 }}）
              </option>
            </select>
          </label>
          <button class="btn primary" type="button" data-testid="apply-takeover-btn" :disabled="!!detailBusy" @click="applyTakeover">
            申请接手（岸上采样员）
          </button>
          <div class="app-status" data-testid="takeover-status">
            <template v-if="currentApplication">
              最新申请：{{ currentApplication.申请人 }} ·
              <span class="badge badge-pending">{{ currentApplication.状态 }}</span>
              <span class="cell-sub">{{ currentApplication.申请时间 }}</span>
            </template>
            <span v-else class="muted-text">暂无接手申请</span>
          </div>
          <button class="btn" type="button" data-testid="approve-takeover-btn" :disabled="!!detailBusy" @click="approveTakeover">
            值班员核验并确认交接
          </button>
        </div>

        <!-- 回执回传 -->
        <div class="work-card" data-testid="receipt-card">
          <h4>上传原签领回执与实际取样状态</h4>
          <label class="field">
            <span>签领回执编号</span>
            <input v-model="receiptForm.receiptNo" data-testid="receipt-no-input" placeholder="例如 QZ-E7-20261205-0658" />
          </label>
          <label class="field">
            <span>实办时间</span>
            <input v-model="receiptForm.actualTime" data-testid="receipt-time-input" placeholder="例如 2026-12-05 07:12" />
          </label>
          <label class="field">
            <span>实际取样状态</span>
            <select v-model="receiptForm.samplingStatus" data-testid="sampling-status-select">
              <option value="">未填报 / 待回传</option>
              <option value="未取样">未取样（原人尚未取样）</option>
              <option value="已取样">已取样（原人已取到样）</option>
            </select>
          </label>
          <label class="check-field">
            <input v-model="receiptForm.handedOver" type="checkbox" data-testid="handover-check" />
            <span>收到原签领人交还（确认原人未取样）</span>
          </label>
          <div class="card-actions">
            <button class="btn primary" type="button" data-testid="upload-receipt-btn" :disabled="!!detailBusy" @click="uploadReceipt">
              上传原签领回执
            </button>
            <button class="btn" type="button" data-testid="handover-btn" :disabled="!!detailBusy" @click="registerHandover">
              仅登记原人交还
            </button>
          </div>
        </div>

        <!-- 现场结果 -->
        <div class="work-card" data-testid="result-card">
          <h4>巡塘现场结果（按复测单号）</h4>
          <label class="field">
            <span>现场溶解氧读数</span>
            <input v-model="resultForm.do" data-testid="result-do-input" placeholder="3.8" />
          </label>
          <label class="field">
            <span>实测点位</span>
            <input v-model="resultForm.point" data-testid="result-point-input" :placeholder="selectedOrder.点位" />
          </label>
          <label class="field">
            <span>提交人（留空使用当前授权经办人）</span>
            <input v-model="resultForm.submitter" data-testid="result-submitter-input" placeholder="授权经办人姓名" />
          </label>
          <button class="btn primary" type="button" data-testid="submit-result-btn" :disabled="!!detailBusy" @click="submitResult">
            提交现场 3.8mg/L 并登记巡塘记录
          </button>
          <div v-if="selectedOrder.result" class="result-info" data-testid="result-info">
            已登记：巡塘记录 #{{ selectedOrder.result.巡塘记录id }} ·
            {{ selectedOrder.result.点位 }} {{ selectedOrder.result.溶解氧 }} ·
            提交人 {{ selectedOrder.result.提交人 }} · 现场回执
            <strong data-testid="result-receipt-no">{{ selectedOrder.result.回执编号 }}</strong>
          </div>
        </div>

        <!-- 班末关闭 -->
        <div class="work-card" data-testid="close-card">
          <h4>班末关闭复测</h4>
          <p class="panel-hint">
            仅当本单本点位的现场回执已按复测单号登记后才能关闭；
            东区 E8 另一点的 3.8mg/L、同区域无单号巡塘均不能销单。
          </p>
          <button class="btn primary" type="button" data-testid="close-btn" :disabled="!!detailBusy || selectedOrder.status === '已关闭'" @click="closeOrder">
            班末凭现场回执关闭复测
          </button>
          <div v-if="selectedOrder.close" class="close-info" data-testid="close-info">
            已于 {{ selectedOrder.close.关闭时间 }} 由 {{ selectedOrder.close.关闭人 }} 关闭；
            依据回执 <strong>{{ selectedOrder.close.依据回执 }}</strong>
          </div>
        </div>
      </div>

      <!-- 事件流水 -->
      <div class="event-log" data-testid="event-log">
        <h4>复测单流转记录</h4>
        <ul>
          <li v-for="(ev, i) in (selectedOrder.events || [])" :key="i" :data-testid="`event-${i}`">
            <span class="event-time">{{ ev.time }}</span>
            <span class="event-action">{{ ev.action }}</span>
            <span class="event-actor">{{ ev.actor }}</span>
            <span class="event-detail">{{ ev.detail }}</span>
          </li>
        </ul>
      </div>
    </section>

    <!-- ⑤ 巡塘记录按单号核验 -->
    <section class="panel" data-testid="patrol-link-panel">
      <h3 class="panel-title">⑤ 巡塘现场记录核验（按复测单号）</h3>
      <div class="table-scroll">
        <table class="data-table" data-testid="patrol-link-table">
          <thead>
            <tr>
              <th>巡塘记录</th><th>日期</th><th>区域/点位</th><th>巡塘员</th>
              <th>复测单号</th><th>现场溶解氧</th><th>现场回执编号</th><th>销单核验</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in patrolScenarioRows" :key="String(p.id)" :data-testid="`patrol-row-${p.id}`">
              <td>#{{ p.id }}</td>
              <td>{{ p['巡塘日期'] }}</td>
              <td>{{ p['巡塘区域'] }}</td>
              <td>{{ p['巡塘员'] }}</td>
              <td>{{ p['复测单号'] || '—' }}</td>
              <td><span v-if="p['现场溶解氧']" class="do-reading abnormal">{{ p['现场溶解氧'] }}</span><span v-else>—</span></td>
              <td>{{ p['现场回执编号'] || '—' }}</td>
              <td><span class="badge" :class="patrolBadgeClass(p)">{{ patrolBadgeText(p) }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <footer class="page-foot">
      <span>低氧复测工作台 · 与水质检测 / 巡塘记录 / 巡塘领单清单联动</span>
      <span v-if="notice && notice.kind === 'err'" class="error-text">{{ notice.text }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import { retestApi, type RetestRow, type WorkbenchSnapshot } from '@/api/retest-service'

const E7_ORDER_NO = 'FC20261205-E7-0700'

const wb = ref<WorkbenchSnapshot | null>(null)
const patrolRows = ref<RetestRow[]>([])
const loading = ref(false)
const loadError = ref('')
const notice = ref<{ kind: 'ok' | 'err'; text: string } | null>(null)

const checkedSamples = ref<number[]>([])
const chosenSlot = ref('07:30')
const dispatchBusy = ref(false)
const lastDispatchItems = ref<{ sample_id: number; slot: string }[]>([])
const dispatchResults = ref<RetestRow[]>([])

const selectedNo = ref<string>(E7_ORDER_NO)
const detail = ref<RetestRow | null>(null)
const eligibility = ref<RetestRow | null>(null)
const detailBusy = ref('')
const detailNotice = ref<{ kind: 'ok' | 'err'; text: string } | null>(null)

const claimerName = ref('刘大勇')
const applicantName = ref('周洋')
const receiptForm = ref({ receiptNo: '', actualTime: '', samplingStatus: '', handedOver: false })
const resultForm = ref({ do: '3.8', point: '', submitter: '' })

const sampleRecords = computed<RetestRow[]>(() => wb.value?.sample_records ?? [])
const slots = computed<RetestRow[]>(() => wb.value?.slots ?? [])
const orders = computed<RetestRow[]>(() => wb.value?.orders ?? [])
const claimList = computed<RetestRow[]>(() => wb.value?.claim_list ?? [])
const samplers = computed<RetestRow[]>(() => wb.value?.qualified_samplers ?? [])
const selectedOrder = computed<RetestRow | null>(
  () => detail.value ?? orders.value.find((o) => o.复测单号 === selectedNo.value) ?? null,
)
const currentApplication = computed<RetestRow | null>(() => {
  const apps: RetestRow[] = selectedOrder.value?.takeover_applications ?? []
  return [...apps].reverse().find((a) => a.状态 === '申请中') ?? apps[apps.length - 1] ?? null
})

const allPendingChecked = computed<boolean>({
  get() {
    const pending = (wb.value?.pending_samples ?? []) as RetestRow[]
    return pending.length > 0 && pending.every((s) => checkedSamples.value.includes(Number(s.sample_id)))
  },
  set(checked: boolean) {
    checkedSamples.value = checked ? (wb.value?.pending_samples ?? []).map((s) => Number(s.sample_id)) : []
    if (checked) syncSlotForChecked()
  },
})

const patrolScenarioRows = computed<RetestRow[]>(() =>
  patrolRows.value
    .filter((p) => String(p['巡塘日期'] || '').startsWith('2026-12-05') || p['复测单号'] || p['现场溶解氧'])
    .sort((a, b) => Number(a.id) - Number(b.id)),
)

function showNotice(kind: 'ok' | 'err', text: string) {
  notice.value = { kind, text }
}

function isChecked(id: number): boolean {
  return checkedSamples.value.includes(id)
}

function toMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(':').map(Number)
  return (h || 0) * 60 + (m || 0)
}

function nearestSlotTime(suggested: string): string {
  const times = slots.value.map((s) => String(s.time))
  if (!times.length) return chosenSlot.value
  const target = toMinutes(suggested || '07:00')
  const upcoming = times.filter((t) => toMinutes(t) >= target).sort((a, b) => toMinutes(a) - toMinutes(b))
  return upcoming[0] ?? times[times.length - 1] ?? chosenSlot.value
}

function syncSlotForChecked() {
  if (!checkedSamples.value.length) return
  const firstId = checkedSamples.value[0]
  const sample = sampleRecords.value.find((s) => Number(s.sample_id) === firstId)
  if (sample?.suggested_slot) chosenSlot.value = nearestSlotTime(String(sample.suggested_slot))
}

function toggleSample(id: number) {
  if (isChecked(id)) {
    checkedSamples.value = checkedSamples.value.filter((x) => x !== id)
  } else {
    checkedSamples.value = [...checkedSamples.value, id]
    const sample = sampleRecords.value.find((s) => Number(s.sample_id) === id)
    if (sample?.suggested_slot) chosenSlot.value = nearestSlotTime(String(sample.suggested_slot))
  }
}

function toggleAllPending(checked: boolean) {
  allPendingChecked.value = checked
}

async function loadDetail() {
  if (!selectedNo.value) {
    detail.value = null
    eligibility.value = null
    return
  }
  try {
    const data = await retestApi.orderDetail(selectedNo.value)
    detail.value = data.order
    eligibility.value = data.eligibility
    resultForm.value.point = String(data.order?.点位 ?? '')
    resultForm.value.submitter = String(data.eligibility?.authorized_submitter?.name ?? '')
  } catch {
    detail.value = null
    eligibility.value = null
  }
}

async function reload() {
  loading.value = true
  loadError.value = ''
  try {
    const [snapshot, patrolPage] = await Promise.all([
      retestApi.workbench(),
      listEntries('patrol'),
    ])
    wb.value = snapshot
    patrolRows.value = patrolPage.items as unknown as RetestRow[]
    if (!selectedNo.value && snapshot.orders.length) selectedNo.value = String(snapshot.orders[0].复测单号)
    await loadDetail()
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '工作台数据读取失败'
  } finally {
    loading.value = false
  }
}

async function selectOrder(orderNo: string) {
  selectedNo.value = orderNo
  detailNotice.value = null
  await loadDetail()
}

async function refreshEligibility() {
  detailBusy.value = 'eligibility'
  detailNotice.value = null
  try {
    eligibility.value = await retestApi.eligibility(selectedNo.value)
    resultForm.value.submitter = String(eligibility.value.authorized_submitter?.name ?? resultForm.value.submitter)
    detailNotice.value = { kind: 'ok', text: '已按同一复测单刷新当前可提交人判定' }
  } catch (error) {
    detailNotice.value = { kind: 'err', text: error instanceof Error ? error.message : '查询失败' }
  } finally {
    detailBusy.value = ''
  }
}

async function dispatch(retry: boolean) {
  const items = retry
    ? lastDispatchItems.value
    : checkedSamples.value.map((id) => ({ sample_id: id, slot: chosenSlot.value }))
  if (!items.length) {
    showNotice('err', '请先在样本表勾选需要发起复测的低氧异常样本')
    return
  }
  dispatchBusy.value = true
  notice.value = null
  try {
    const res = await retestApi.dispatch({ items })
    if (!res.ok) {
      showNotice('err', res.message)
      return
    }
    lastDispatchItems.value = items
    dispatchResults.value = (res.results ?? []) as RetestRow[]
    showNotice('ok', res.message)
    checkedSamples.value = []
    await reload()
  } catch (error) {
    showNotice('err', error instanceof Error ? error.message : '发单失败，可重试；服务端按样本幂等')
  } finally {
    dispatchBusy.value = false
  }
}

async function claimFromList(orderNo: string) {
  await runDetailAction('claim', () => retestApi.claim(orderNo, { 领单人: claimerName.value || '巡塘值班员' }), orderNo)
}

async function claimSelected() {
  await runDetailAction('claim', () => retestApi.claim(selectedNo.value, {
    领单人: claimerName.value || '巡塘值班员',
    领单方式: '在线领取',
  }))
}

async function applyTakeover() {
  const sampler = samplers.value.find((s) => s.姓名 === applicantName.value)
  await runDetailAction('takeover', () => retestApi.applyTakeover(selectedNo.value, {
    申请人: applicantName.value,
    资质编号: sampler?.资质编号 ?? '',
  }))
}

async function uploadReceipt() {
  if (!receiptForm.value.receiptNo.trim()) {
    detailNotice.value = { kind: 'err', text: '请填写原签领回执编号' }
    return
  }
  await runDetailAction('receipt', () => retestApi.uploadReceipt(selectedNo.value, {
    回执编号: receiptForm.value.receiptNo.trim(),
    实办时间: receiptForm.value.actualTime.trim(),
    实际取样状态: receiptForm.value.samplingStatus,
    已交还: receiptForm.value.handedOver,
  }))
}

async function registerHandover() {
  await runDetailAction('handover', () => retestApi.handover(selectedNo.value, {
    说明: '值班工作台登记原签领人交还',
  }))
}

async function approveTakeover() {
  await runDetailAction('approve', () => retestApi.approveTakeover(selectedNo.value, {
    操作人: wb.value?.duty_officer ?? '值班员',
  }))
}

async function submitResult() {
  if (!resultForm.value.do.trim()) {
    detailNotice.value = { kind: 'err', text: '请填写现场溶解氧读数（如 3.8mg/L）' }
    return
  }
  await runDetailAction('result', () => retestApi.submitResult(selectedNo.value, {
    现场溶解氧: resultForm.value.do.trim(),
    实测点位: resultForm.value.point.trim() || selectedOrder.value?.点位,
    提交人: resultForm.value.submitter.trim(),
  }))
}

async function closeOrder() {
  await runDetailAction('close', () => retestApi.close(selectedNo.value, {
    关闭人: wb.value?.duty_officer ?? '班末值班员',
  }))
}

async function runDetailAction(key: string, call: () => Promise<{ ok: boolean; message: string }>, orderNo?: string) {
  detailBusy.value = key
  detailNotice.value = null
  try {
    const res = await call()
    if (!res.ok) {
      detailNotice.value = { kind: 'err', text: res.message }
      showNotice('err', res.message)
      return
    }
    detailNotice.value = { kind: 'ok', text: res.message }
    showNotice('ok', res.message)
    if (orderNo) selectedNo.value = orderNo
    await reload()
  } catch (error) {
    const text = error instanceof Error ? error.message : '操作失败'
    detailNotice.value = { kind: 'err', text }
    showNotice('err', text)
  } finally {
    detailBusy.value = ''
  }
}

function orderStatusClass(status: string): string {
  switch (status) {
    case '已关闭': return 'badge-closed'
    case '已提交结果': return 'badge-result'
    case '已改派': return 'badge-transfer'
    case '执行中': return 'badge-running'
    case '已领取': return 'badge-claimed'
    case '待领取': return 'badge-pending'
    default: return 'badge-normal'
  }
}

function claimStatusClass(status: string): string {
  if (status === '已领取') return 'badge-claimed'
  if (status === '待领取') return 'badge-pending'
  return 'badge-normal'
}

function samplingStatusClass(status: string): string {
  return status === '已取样' ? 'badge-abnormal' : 'badge-created'
}

function patrolBadgeText(p: RetestRow): string {
  const no = String(p['复测单号'] || '')
  if (no === selectedNo.value) return `本单回执（${selectedNo.value}）`
  if (no) return `其他复测单 ${no}`
  return '无单号例行巡塘'
}

function patrolBadgeClass(p: RetestRow): string {
  const no = String(p['复测单号'] || '')
  if (no === selectedNo.value) return 'badge-created'
  if (no) return 'badge-other'
  return 'badge-muted'
}

onMounted(reload)
</script>

<style scoped>
.retest-page { --retest-brand: #175849; }
.shift-tag { font-size: 12px; color: var(--muted); border: 1px solid var(--border); border-radius: 999px; padding: 6px 12px; background: #fff; white-space: nowrap; }
.rule-hints { display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 14px; }
.rule-chip { font-size: 12px; background: #e6ede7; color: #344e40; border: 1px solid #cfdbd5; border-radius: 999px; padding: 4px 12px; }
.rule-chip.warn { background: #fdf3e7; color: #8a5310; border-color: #ecd3b2; }
.notice { display: flex; align-items: center; justify-content: space-between; gap: 12px; border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; font-size: 13px; border: 1px solid transparent; }
.notice.ok { background: #e7f4ec; color: #155724; border-color: #b7dfc4; }
.notice.err { background: #fdecea; color: #b42318; border-color: #f3c2bd; }
.notice.inline { margin: 8px 0; }
.notice-close { border: none; background: transparent; font-size: 18px; line-height: 1; cursor: pointer; color: inherit; }
.board-grid { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(280px, 1fr); gap: 14px; margin-bottom: 14px; align-items: start; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 14px; }
.panel-title { margin: 0 0 12px; font-size: 16px; color: #192e27; }
.panel h4 { margin: 0 0 10px; font-size: 14px; color: #344e40; }
.panel-hint { font-size: 12px; color: var(--muted); line-height: 1.7; margin: 10px 0 0; }
.col-check { width: 36px; text-align: center; }
.cell-sub { font-size: 12px; color: var(--muted); margin-top: 2px; line-height: 1.5; }
.muted-text { color: var(--muted); font-size: 12px; }
.rule-note { color: #8a5310; }
.do-reading { font-family: 'IBM Plex Mono', monospace; font-weight: 700; }
.do-reading.abnormal { color: #b42318; }
.badge { display: inline-block; font-size: 12px; padding: 2px 8px; border-radius: 999px; white-space: nowrap; background: #f0f2f5; color: #475467; }
.badge-abnormal { background: #fdecea; color: #b42318; }
.badge-supplement { background: #fdf3e7; color: #8a5310; }
.badge-normal { background: #eef2f7; color: #475467; }
.badge-pending { background: #fff3cd; color: #856404; }
.badge-claimed { background: #e0ecff; color: #1d4ed8; }
.badge-running { background: #e0f2fe; color: #0369a1; }
.badge-result { background: #e7f4ec; color: #155724; }
.badge-closed { background: #d4edda; color: #155724; }
.badge-transfer { background: #ede9fe; color: #6d28d9; }
.badge-created { background: #d4edda; color: #155724; }
.badge-idempotent { background: #e0ecff; color: #1d4ed8; }
.badge-other { background: #fdf3e7; color: #8a5310; }
.badge-muted { background: #f0f2f5; color: #667085; }
.row-supplement { background: #fffaf2; }
.row-linked { background: #f8fbf9; }
.order-selected { outline: 2px solid #708c70; outline-offset: -2px; }
.dispatch-bar { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-top: 14px; padding-top: 14px; border-top: 1px dashed var(--border); }
.slot-pick { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.slot-pick select, .field input, .field select, .inline-field input { font: inherit; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; background: #fff; }
.dispatch-result { margin-top: 12px; border: 1px solid #b7dfc4; background: #f4faf6; border-radius: 8px; padding: 10px 12px; }
.dispatch-line { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 4px 0; font-size: 13px; }
.slot-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.slot-list li { border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
.slot-list li.active { border-color: var(--retest-brand); background: #f1f6f2; }
.slot-list label { display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 13px; }
.slot-time { font-family: 'IBM Plex Mono', monospace; font-weight: 700; min-width: 42px; }
.slot-meta { color: var(--muted); font-size: 12px; }
.scenario-card { margin-top: 14px; border: 1px solid #cfdbd5; border-radius: 8px; padding: 12px; background: #fafcfb; }
.scenario-card dl { margin: 0; display: grid; grid-template-columns: 86px 1fr; gap: 6px 10px; font-size: 12.5px; }
.scenario-card dt { color: var(--muted); }
.scenario-card dd { margin: 0; }
.danger { color: #b42318; }
.claim-toolbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; margin-bottom: 12px; }
.inline-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.inline-field input { min-width: 180px; }
.detail-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.handler-bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; background: #f1f6f2; border: 1px solid #cfdbd5; border-radius: 8px; padding: 10px 14px; margin: 12px 0; font-size: 14px; }
.handler-label { color: var(--muted); font-size: 13px; }
.eligibility-box { border: 1px solid #cfdbd5; border-radius: 10px; padding: 14px; margin-bottom: 14px; background: #fafcfb; }
.eligibility-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.eligibility-head h4 { margin: 0; }
.eligibility-result p { margin: 8px 0; font-size: 13.5px; }
.authorized-name { font-size: 18px; color: #175849; margin: 0 6px; }
.eligibility-reason { color: #344e40; line-height: 1.7; }
.eligibility-meta { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: var(--muted); }
.workflow-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.work-card { border: 1px solid var(--border); border-radius: 10px; padding: 14px; display: flex; flex-direction: column; gap: 10px; background: #fff; }
.field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.field input, .field select { width: 100%; }
.check-field { display: flex; gap: 8px; align-items: flex-start; font-size: 12.5px; color: #344e40; }
.check-field input { margin-top: 2px; }
.card-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.app-status { font-size: 12.5px; color: #344e40; line-height: 1.7; }
.result-info, .close-info { font-size: 12.5px; line-height: 1.7; background: #f4faf6; border: 1px solid #b7dfc4; border-radius: 8px; padding: 8px 10px; }
.close-info { background: #eef6f0; }
.event-log { margin-top: 16px; border-top: 1px dashed var(--border); padding-top: 12px; }
.event-log ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.event-log li { display: grid; grid-template-columns: 132px 96px 90px 1fr; gap: 10px; font-size: 12.5px; line-height: 1.6; border-left: 3px solid #708c70; background: #fafcfb; padding: 8px 10px; border-radius: 0 8px 8px 0; }
.event-time { font-family: 'IBM Plex Mono', monospace; color: var(--muted); }
.event-action { font-weight: 700; color: #175849; }
.event-actor { color: #475467; }
.event-detail { color: #344e40; }
@media (max-width: 980px) {
  .board-grid { grid-template-columns: 1fr; }
  .event-log li { grid-template-columns: 1fr; gap: 2px; }
}
</style>
