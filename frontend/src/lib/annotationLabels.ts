import type { TFunction } from './i18n';

export const COLOR_HEX: Record<string, string> = {
  yellow: '#e6c34a', red: '#d9534f', green: '#5cb85c', blue: '#5b9bd5',
  pink: '#e8afcf', grey: '#a0a0a0',
};

export const sourceLabel = (source: string | null, t: TFunction): string => {
  switch (source) {
    case 'kobo': return t('Kobo');
    case 'koreader': return t('KOReader');
    case 'webreader': return t('Web reader');
    case 'textquote': return t('Reading app');
    case 'crosspoint': return t('CrossPoint');
    default: return t('Unknown source');
  }
};
