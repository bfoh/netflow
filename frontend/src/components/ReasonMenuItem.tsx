import { Menu, type MenuItemProps, Text } from '@mantine/core';
import type { ComponentPropsWithoutRef } from 'react';

/** A menu item that says why it cannot be chosen (D-141), like ReasonButton: the reason is
 *  part of the item, so it is read with it. */
export function ReasonMenuItem({ reason, disabled, children, ...props }: MenuItemProps & ComponentPropsWithoutRef<'button'> & {
  /** Why it is disabled; shown only while it is. */
  reason?: string | null;
}) {
  const why = disabled && reason ? reason : null;
  return (
    <Menu.Item {...props} disabled={!!disabled}>
      {children}
      {why && <Text component="span" display="block" size="xs" c="dimmed">{why}</Text>}
    </Menu.Item>
  );
}
