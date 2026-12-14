import type { TFunction } from './i18n';

/* The API normalises the stored wire hex to a display name (F-5769c9), so this
 * keys on names and must cover the WHOLE Kobo palette — pink and grey included.
 * Every organic highlight from a greyscale device (Clara BW) is grey; without a
 * grey entry they all fall through to yellow, which is the bug the highlights
 * page was showing. `red` has no Kobo equivalent and is web-reader only. */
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
