import { Organization, OrganizationService } from "@/features/api/gen";
import {
  ServiceBlock,
  useServiceBlock,
} from "@/features/ui/components/service/ServiceBlock";

export const RegularServiceBlock = (props: {
  service: OrganizationService;
  organization: Organization;
}) => {
  const blockProps = useServiceBlock(props.service, props.organization);
  return <ServiceBlock {...blockProps} />;
};
