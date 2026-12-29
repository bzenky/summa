import type { PlaylistResult, Progress, Status } from './api';

const en = {
  loading: 'Loading',
  delete: 'Delete',
  playFrom: (stamp: string) => `Play from ${stamp}`,
  backToHistory: 'Back to history',
  history: 'History',
  summary: 'Summary',
  topics: 'Topics',
  sameAsVideo: 'Same as the video',
  summaryLanguage: 'Summary language',
  transcriptSource: 'Transcript source',
  summaryLength: 'Summary length',
  lengths: { short: 'Short', standard: 'Standard', detailed: 'Detailed' },
  audioNote: 'Transcribes on this computer. Slower than captions, about 20 minutes per hour of video.',
  cannotReachServer: 'Cannot reach the summa server',
  uiLanguage: 'Interface language',

  status: {
    queued: 'Queued',
    running: 'Running',
    done: 'Done',
    no_captions: 'No captions',
    failed: 'Failed',
  } satisfies Record<Status, string>,

  progress: {
    cancelling: 'Cancelling',
    waiting: 'Waiting in the queue',
    starting: 'Starting',
    cancel: 'Cancel',
    step: ({ step, done, total }: Progress): string => {
      switch (step) {
        case 'translating':
          return 'Translating';
        case 'fetching_info':
          return 'Fetching video info';
        case 'fetching_captions':
          return 'Fetching captions';
        case 'downloading_audio':
          return 'Downloading audio';
        case 'loading_speech_model':
          return 'Loading speech model';
        case 'transcribing':
          return done == null ? 'Transcribing audio' : `Transcribing audio ${done}%`;
        case 'summarizing':
          return done == null ? 'Summarizing' : `Summarizing part ${done} of ${total}`;
        case 'writing_summary':
          return 'Writing summary';
      }
    },
  },

  ollama: {
    ready: 'Ollama is running and has the model',
    missing: (model: string) => `The model is not pulled. Run: ollama pull ${model}`,
    offline: 'Ollama is not reachable. Is it running?',
  },

  home: {
    pasteLink: 'Paste a YouTube link',
    fromCaptions: 'From YouTube captions',
    transcribeAudio: 'Transcribe the audio',
    adding: 'Adding',
    summarize: 'Summarize',
    search: 'Search titles, topics and summaries',
    searchLabel: 'Search history',
    filterLabel: 'Filter by status',
    all: 'All',
    active: 'Active',
    empty: 'Nothing here yet. Paste a link above.',
    noMatch: 'No videos match.',
    playlistQueued: ({ title, queued, skipped, remaining }: PlaylistResult): string => {
      const from = title ? ` from “${title}”` : '';
      const parts = [
        queued
          ? `Queued ${queued} ${queued === 1 ? 'video' : 'videos'}${from}.`
          : `Nothing new to queue${from}.`,
      ];
      if (skipped) parts.push(`${skipped} already in your history.`);
      if (remaining) parts.push(`${remaining} more left: paste the link again to queue them.`);
      return parts.join(' ');
    },
  },

  card: {
    noSpeech: 'No speech found',
    noCaptions: 'No captions available',
  },

  video: {
    notFound: 'Video not found',
    maybeDeleted: 'It may have been deleted.',
    fromAudio: 'Transcribed from audio',
    updated: (date: string) => `Updated ${date}`,
    watchOnYouTube: 'Watch on YouTube',
    resummarizeMenu: 'Re-summarize…',
    summaryIn: 'Summary in',
    fromCaptions: 'From captions',
    transcribeAudio: 'Transcribe audio',
    translate: 'Translate',
    resummarize: 'Re-summarize',
    resummarizeFromScratch: 'Re-summarize from scratch',
    translateNote:
      'Translate keeps the topics and timestamps and makes a single model call. Re-summarize reads the whole video again and may pick different topics.',
    confirmDelete: 'Delete this video and its summary?',
    ask: 'Ask',
    tabsLabel: 'Summary or questions',
    copyLabel: 'Copy or download summary',
    copy: 'Copy',
    copyMarkdown: 'Copy as Markdown',
    download: 'Download .md',
    copied: 'Copied',
    copiedStatus: 'Copied to the clipboard',
    copyFailedStatus: 'Could not copy',
    copyFailed: 'Could not copy. The browser blocked clipboard access.',
    translatingPrevious: 'Translating. Showing the previous summary.',
    resummarizingPrevious: 'Re-summarizing. Showing the previous summary.',
    noSpeech: 'No speech was found in the audio, so there is nothing to summarize.',
    noCaptions: 'This video has no captions on YouTube.',
    noCaptionsHelp:
      'summa can download the audio and transcribe it on this computer. This takes a few minutes per hour of video, and the transcript is less accurate than real captions.',
    retry: 'Retry',
  },

  ask: {
    placeholder: 'Ask about this video',
    label: 'Your question',
    submit: 'Ask',
    thinking: 'Thinking… this can take a minute, or a few on a long video.',
  },

  player: {
    failed: 'The player could not load.',
    openOnYouTube: 'Open on YouTube',
  },
};

export type Messages = typeof en;

const ptBR: Messages = {
  loading: 'Carregando',
  delete: 'Excluir',
  playFrom: (stamp) => `Tocar a partir de ${stamp}`,
  backToHistory: 'Voltar ao histórico',
  history: 'Histórico',
  summary: 'Resumo',
  topics: 'Tópicos',
  sameAsVideo: 'Igual ao vídeo',
  summaryLanguage: 'Idioma do resumo',
  transcriptSource: 'Origem da transcrição',
  summaryLength: 'Tamanho do resumo',
  lengths: { short: 'Curto', standard: 'Padrão', detailed: 'Detalhado' },
  audioNote:
    'Transcreve neste computador. Mais lento que as legendas, cerca de 20 minutos por hora de vídeo.',
  cannotReachServer: 'Não foi possível conectar ao servidor do summa',
  uiLanguage: 'Idioma da interface',

  status: {
    queued: 'Na fila',
    running: 'Em andamento',
    done: 'Pronto',
    no_captions: 'Sem legendas',
    failed: 'Falhou',
  },

  progress: {
    cancelling: 'Cancelando',
    waiting: 'Aguardando na fila',
    starting: 'Iniciando',
    cancel: 'Cancelar',
    step: ({ step, done, total }) => {
      switch (step) {
        case 'translating':
          return 'Traduzindo';
        case 'fetching_info':
          return 'Buscando informações do vídeo';
        case 'fetching_captions':
          return 'Buscando legendas';
        case 'downloading_audio':
          return 'Baixando o áudio';
        case 'loading_speech_model':
          return 'Carregando o modelo de fala';
        case 'transcribing':
          return done == null ? 'Transcrevendo o áudio' : `Transcrevendo o áudio ${done}%`;
        case 'summarizing':
          return done == null ? 'Resumindo' : `Resumindo parte ${done} de ${total}`;
        case 'writing_summary':
          return 'Escrevendo o resumo';
      }
    },
  },

  ollama: {
    ready: 'O Ollama está rodando e tem o modelo',
    missing: (model) => `O modelo não foi baixado. Rode: ollama pull ${model}`,
    offline: 'O Ollama não está acessível. Ele está rodando?',
  },

  home: {
    pasteLink: 'Cole um link do YouTube',
    fromCaptions: 'Das legendas do YouTube',
    transcribeAudio: 'Transcrever o áudio',
    adding: 'Adicionando',
    summarize: 'Resumir',
    search: 'Buscar títulos, tópicos e resumos',
    searchLabel: 'Buscar no histórico',
    filterLabel: 'Filtrar por status',
    all: 'Todos',
    active: 'Ativos',
    empty: 'Nada aqui ainda. Cole um link acima.',
    noMatch: 'Nenhum vídeo encontrado.',
    playlistQueued: ({ title, queued, skipped, remaining }: PlaylistResult): string => {
      const from = title ? ` de “${title}”` : '';
      const parts = [
        queued
          ? `${queued} ${queued === 1 ? 'vídeo adicionado' : 'vídeos adicionados'} à fila${from}.`
          : `Nada novo para adicionar${from}.`,
      ];
      if (skipped) parts.push(`${skipped} já ${skipped === 1 ? 'está' : 'estão'} no seu histórico.`);
      if (remaining) parts.push(`Faltam ${remaining}: cole o link de novo para adicioná-los.`);
      return parts.join(' ');
    },
  },

  card: {
    noSpeech: 'Nenhuma fala encontrada',
    noCaptions: 'Sem legendas disponíveis',
  },

  video: {
    notFound: 'Vídeo não encontrado',
    maybeDeleted: 'Ele pode ter sido excluído.',
    fromAudio: 'Transcrito do áudio',
    updated: (date) => `Atualizado em ${date}`,
    watchOnYouTube: 'Assistir no YouTube',
    resummarizeMenu: 'Resumir de novo…',
    summaryIn: 'Resumo em',
    fromCaptions: 'Das legendas',
    transcribeAudio: 'Transcrever o áudio',
    translate: 'Traduzir',
    resummarize: 'Resumir de novo',
    resummarizeFromScratch: 'Resumir do zero',
    translateNote:
      'Traduzir mantém os tópicos e os horários e faz uma única chamada ao modelo. Resumir de novo lê o vídeo inteiro outra vez e pode escolher outros tópicos.',
    confirmDelete: 'Excluir este vídeo e o resumo dele?',
    ask: 'Perguntar',
    tabsLabel: 'Resumo ou perguntas',
    copyLabel: 'Copiar ou baixar o resumo',
    copy: 'Copiar',
    copyMarkdown: 'Copiar como Markdown',
    download: 'Baixar .md',
    copied: 'Copiado',
    copiedStatus: 'Copiado para a área de transferência',
    copyFailedStatus: 'Não foi possível copiar',
    copyFailed: 'Não foi possível copiar. O navegador bloqueou o acesso à área de transferência.',
    translatingPrevious: 'Traduzindo. Mostrando o resumo anterior.',
    resummarizingPrevious: 'Resumindo de novo. Mostrando o resumo anterior.',
    noSpeech: 'Nenhuma fala foi encontrada no áudio, então não há nada para resumir.',
    noCaptions: 'Este vídeo não tem legendas no YouTube.',
    noCaptionsHelp:
      'O summa pode baixar o áudio e transcrevê-lo neste computador. Isso leva alguns minutos por hora de vídeo, e a transcrição é menos precisa que legendas de verdade.',
    retry: 'Tentar de novo',
  },

  ask: {
    placeholder: 'Pergunte sobre este vídeo',
    label: 'Sua pergunta',
    submit: 'Perguntar',
    thinking: 'Pensando… isso pode levar um minuto, ou alguns em um vídeo longo.',
  },

  player: {
    failed: 'Não foi possível carregar o player.',
    openOnYouTube: 'Abrir no YouTube',
  },
};

const catalogs = { en, 'pt-BR': ptBR } satisfies Record<string, Messages>;

export type Locale = keyof typeof catalogs;

/** Each locale named in its own language, for the picker. */
export const LOCALE_NAMES: Record<Locale, string> = { en: 'English', 'pt-BR': 'Português' };

const LOCALE_KEY = 'summa.uiLocale';

function storedLocale(): Locale | null {
  try {
    const value = localStorage.getItem(LOCALE_KEY);
    return value && value in catalogs ? (value as Locale) : null;
  } catch {
    return null;
  }
}

/** Remembers the reader's choice over the browser's, then reloads to show it. */
export function chooseLocale(next: Locale) {
  try {
    localStorage.setItem(LOCALE_KEY, next);
  } catch {}
  location.reload();
}

/** The first of the browser's preferred languages that summa has words for. */
function pickLocale(preferred: readonly string[]): Locale {
  for (const tag of preferred) {
    const lang = tag.toLowerCase();
    if (lang.startsWith('pt')) return 'pt-BR';
    if (lang.startsWith('en')) return 'en';
  }
  return 'en';
}

export const locale: Locale = storedLocale() ?? pickLocale(navigator.languages);
document.documentElement.lang = locale;

export const t: Messages = catalogs[locale];
