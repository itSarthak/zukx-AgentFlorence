import { Card, Stack, Title } from "@mantine/core";
import type { ReactNode } from "react";

export function Tile({ title, span = 4, children }: { title: string; span?: 4 | 8 | 12; children: ReactNode }) {
  return (
    <div className={`span-${span}`}>
      <Card withBorder radius="lg" padding="md" className="tile">
        <Stack gap="sm">
          <Title order={5}>{title}</Title>
          {children}
        </Stack>
      </Card>
    </div>
  );
}
