// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { ActionButton } from './ActionButton';

it('checks status only on demand and renders per-host results', async () => {
  const onAction = vi.fn().mockResolvedValue({
    success: true, message: 'OpenSLUM · 12:00 UTC',
    mirrorStatus: [
      { group: 'Library Genesis', host: 'one.example', status: 'PROTECTED', local: 'No catalog' },
      { group: 'Library Genesis', host: 'two.example', status: 'DOWN' },
    ],
  });
  render(<ActionButton field={{ type: 'ActionButton', key: 'check_mirror_status', label: 'Check OpenSLUM', style: 'default' }} onAction={onAction} />);
  expect(onAction).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button'));
  await screen.findByText('one.example');
  expect(screen.getAllByText('Library Genesis')).toHaveLength(1);
  expect(screen.getByText('PROTECTED')).toBeTruthy();
  expect(screen.getByText('Local · No catalog')).toBeTruthy();
  expect(screen.getByText('DOWN')).toBeTruthy();
  expect(screen.getByRole('link').getAttribute('href')).toBe('https://open-slum.org/');
});
