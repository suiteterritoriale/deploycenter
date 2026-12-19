import { PropsWithChildren } from "react";
import { MainLayout } from "@gouvfr-lasuite/ui-components";
import { useParams } from "@tanstack/react-router";

import { OperatorProvider } from "@/features/providers/operator";
import { FeedbackWidget } from "@/features/ui/components/feedback-widget";
import { Toaster } from "@/features/ui/components/toaster/Toaster";
import { HeaderIcon, HeaderRight } from "./header/Header";
import { LeftPanel } from "./left-panel/LeftPanel";

/**
 * Layout of the logged-in pages, under /operators.
 */
export const ExplorerLayout = ({ children }: PropsWithChildren) => {
  // The panel only holds operator-scoped navigation, so on the operator picker
  // it would be an empty column.
  const isOperatorScoped = !!useParams({ strict: false }).operator_id;

  return (
    <OperatorProvider>
      {/* hideLeftPanelOnDesktop only covers desktop: the kit always renders
          the mobile drawer and its burger. The class hides those two, and
          display:contents keeps the wrapper out of the layout. */}
      <div className={isOperatorScoped ? undefined : "dc__no-left-panel"}>
        <MainLayout
          leftPanelContent={<LeftPanel />}
          hideLeftPanelOnDesktop={!isOperatorScoped}
          enableResize
          icon={<HeaderIcon />}
          rightHeaderContent={<HeaderRight />}
        >
          {children}
          <Toaster />
          <FeedbackWidget />
        </MainLayout>
      </div>
    </OperatorProvider>
  );
};
