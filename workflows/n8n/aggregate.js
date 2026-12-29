// 日报汇总。与后端 app/services/reports.py 的 summarize() 逻辑一致，测试会逐日比对两者结果。
// 修改后运行 python3 scripts/build_n8n_workflow.py 重新生成流程 JSON。
const NEGATIVE = /投诉|差评|差劲|骗|太慢|生气|失望|忍|没人管|退钱/;

function summarize(data) {
  const topics = new Map();
  for (const record of data.records) {
    for (const q of record.questions) {
      const label = data.topics[q.topic];
      if (!label) continue;
      if (!topics.has(label)) topics.set(label, { topic: label, count: 0, examples: [], conversation_ids: [] });
      const entry = topics.get(label);
      entry.count += 1;
      if (entry.examples.length < 3 && !entry.examples.includes(q.text)) entry.examples.push(q.text);
      if (!entry.conversation_ids.includes(record.conversation_id)) entry.conversation_ids.push(record.conversation_id);
    }
  }

  const complaints = [];
  for (const record of data.records) {
    const negative = record.questions.find((q) => NEGATIVE.test(q.text));
    const reasons = [];
    if (negative) reasons.push('出现不满表述');
    if (record.rating !== null && record.rating <= 2) reasons.push(`评分 ${record.rating} 分`);
    if (record.resolved === false) reasons.push('顾客反馈未解决');
    if (reasons.length) {
      const last = record.questions.length ? record.questions[record.questions.length - 1].text : '';
      complaints.push({ conversation_id: record.conversation_id, reason: reasons.join('、'), excerpt: negative ? negative.text : last });
    }
  }

  const byCodePoint = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  return {
    date: data.date,
    stats: data.stats,
    top_questions: [...topics.values()].sort((a, b) => b.count - a.count || byCodePoint(a.topic, b.topic)).slice(0, 5),
    complaints,
    open_tickets: data.open_tickets,
  };
}
