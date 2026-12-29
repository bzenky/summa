import type { Job, Summary } from './api';
import { t } from './i18n';
import { jobTitle, timestampToSeconds } from './format';

type Done = Job & { summary: Summary };

const videoUrl = (job: Job, seconds?: number | null) =>
  `https://youtu.be/${job.video_id}${seconds ? `?t=${seconds}` : ''}`;

const paragraphs = (job: Done) => job.summary.summary.split(/\n{2,}/);

const escape = (text: string) =>
  text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);

export function toMarkdown(job: Done): string {
  const topics = job.summary.topics.map((t) => {
    const stamp = t.start ? `[${t.start}](${videoUrl(job, timestampToSeconds(t.start))}) ` : '';
    return `- ${stamp}**${t.title}**: ${t.explanation}`;
  });
  return [
    `# ${jobTitle(job)}`,
    videoUrl(job),
    `## ${t.summary}`,
    ...paragraphs(job),
    `## ${t.topics}`,
    topics.join('\n'),
  ].join('\n\n');
}

export function toPlainText(job: Done): string {
  const topics = job.summary.topics.map((t) => `${t.start ?? '--:--'}  ${t.title}\n       ${t.explanation}`);
  return [jobTitle(job), videoUrl(job), t.summary, ...paragraphs(job), t.topics, topics.join('\n\n')].join(
    '\n\n',
  );
}

export function toHtml(job: Done): string {
  const topics = job.summary.topics.map((t) => {
    const stamp = t.start
      ? `<a href="${videoUrl(job, timestampToSeconds(t.start))}">${escape(t.start)}</a> `
      : '';
    return `<li>${stamp}<strong>${escape(t.title)}</strong>: ${escape(t.explanation)}</li>`;
  });
  return [
    `<h1>${escape(jobTitle(job))}</h1>`,
    `<p><a href="${videoUrl(job)}">${videoUrl(job)}</a></p>`,
    `<h2>${t.summary}</h2>`,
    ...paragraphs(job).map((p) => `<p>${escape(p)}</p>`),
    `<h2>${t.topics}</h2>`,
    `<ul>${topics.join('')}</ul>`,
  ].join('');
}

/** Rich copy: apps that take formatting get HTML, plain fields get clean text. */
export async function copyRich(job: Done): Promise<void> {
  const plain = toPlainText(job);
  if (typeof ClipboardItem === 'undefined') return navigator.clipboard.writeText(plain);
  await navigator.clipboard.write([
    new ClipboardItem({
      'text/html': new Blob([toHtml(job)], { type: 'text/html' }),
      'text/plain': new Blob([plain], { type: 'text/plain' }),
    }),
  ]);
}

export const copyMarkdown = (job: Done) => navigator.clipboard.writeText(toMarkdown(job));

/** The title, without the characters that file systems and Obsidian links refuse. */
function fileName(job: Done): string {
  const title = jobTitle(job)
    .replace(/[\\/:*?"<>|#^[\]\p{Cc}]/gu, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[. ]+/, '');
  return `${Array.from(title).slice(0, 80).join('').trim() || job.video_id}.md`;
}

export function downloadMarkdown(job: Done): void {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([`${toMarkdown(job)}\n`], { type: 'text/markdown' }));
  link.download = fileName(job);
  link.click();
  URL.revokeObjectURL(link.href);
}
