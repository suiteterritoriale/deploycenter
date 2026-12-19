import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Icon,
  Spinner,
  TextArea,
  VariantType,
} from "@gouvfr-lasuite/ui-components";
import { Container } from "@/features/layouts/components/container/Container";
import { Breadcrumbs } from "@/features/ui/components/breadcrumbs/Breadcrumbs";
import { useQueryClient } from "@tanstack/react-query";
import { invalidateOrganizations } from "@/features/api/cache";
import {
  AddOrganizationStatusEnum as AddOrganizationsStatus,
  AddOrganizationsResponse,
  PreviewEntry,
  PreviewResponse,
  Scope,
  useOperatorsAddOrganizationsCreate,
  useOperatorsAddOrganizationsPreviewCreate,
  useOperatorsAddOrganizationsRetrieve,
} from "@/features/api/gen";

type Step = "input" | "confirm" | "done";

const BADGE_TYPES: Record<
  AddOrganizationsStatus,
  "success" | "neutral" | "warning" | "danger"
> = {
  new: "success",
  existing: "neutral",
  outside_scope: "warning",
  not_found: "danger",
  invalid: "danger",
};

// What the confirmation screen lists first: what needs attention.
const STATUS_ORDER: AddOrganizationsStatus[] = [
  "outside_scope",
  "invalid",
  "not_found",
  "new",
  "existing",
];

const AddOrganizationsPage = () => {
  const { operator_id: operatorId } = Route.useParams();
  // Keyed by operator: moving to another one starts from scratch, so a preview
  // (or a pending request) of the first can not be confirmed on the second.
  return <AddOrganizations key={operatorId} operatorId={operatorId} />;
};

function AddOrganizations({ operatorId }: { operatorId: string }) {
  const navigate = useNavigate();
  const { t } = useTranslation();

  const [step, setStep] = useState<Step>("input");
  const [codes, setCodes] = useState("");
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  // A superuser has to say it a second time before leaving the scope.
  const [allowOutside, setAllowOutside] = useState(false);
  const [result, setResult] = useState<AddOrganizationsResponse | null>(null);

  const infoQuery = useOperatorsAddOrganizationsRetrieve(operatorId);
  const info = infoQuery.data?.data;
  const isInfoLoading = infoQuery.isLoading;
  const isInfoError = infoQuery.isError;
  const queryClient = useQueryClient();
  const previewMutation = useOperatorsAddOrganizationsPreviewCreate();
  const addMutation = useOperatorsAddOrganizationsCreate({
    mutation: {
      onSuccess: (_data, { operatorId }) =>
        invalidateOrganizations(queryClient, operatorId),
    },
  });

  const entriesByStatus = useMemo(() => {
    const groups: Record<AddOrganizationsStatus, PreviewEntry[]> = {
      new: [],
      existing: [],
      outside_scope: [],
      not_found: [],
      invalid: [],
    };
    for (const entry of preview?.entries ?? []) {
      groups[entry.status].push(entry);
    }
    return groups;
  }, [preview]);

  const canBypass = preview?.can_bypass_scope ?? false;
  const outsideCount = entriesByStatus.outside_scope.length;

  // What the confirmation adds: the organizations outside the scope only when
  // it was explicitly bypassed.
  const toAdd = [
    ...entriesByStatus.new,
    ...(canBypass && allowOutside ? entriesByStatus.outside_scope : []),
  ];

  // Errors are shown by the global mutation handler (queryClient.tsx): the step
  // only changes on success.
  const onPreview = () =>
    previewMutation.mutate(
      { operatorId, data: { codes } },
      {
        onSuccess: ({ data }) => {
          setPreview(data);
          setAllowOutside(false);
          setStep("confirm");
        },
      }
    );

  const onConfirm = () =>
    addMutation.mutate(
      {
        operatorId,
        data: {
          organizations: toAdd.flatMap((entry) =>
            entry.organization ? [entry.organization.id] : []
          ),
          allow_outside_scope: canBypass && allowOutside,
        },
      },
      {
        onSuccess: ({ data }) => {
          setResult(data);
          setStep("done");
        },
      }
    );

  const onRestart = () => {
    setCodes("");
    setPreview(null);
    setResult(null);
    setAllowOutside(false);
    setStep("input");
  };

  const departements = info?.departements ?? [];
  const epcis = info?.epcis ?? [];

  // The scope in one line, for the messages about organizations outside it.
  const scopeText = (scope: Scope) =>
    [
      scope.departements.length > 0
        ? `${t("add_organizations.departements")} ${scope.departements.join(", ")}`
        : "",
      scope.epcis.length > 0
        ? `${t("add_organizations.epcis")} ${scope.epcis
            .map((epci) => epci.name ?? epci.siren)
            .join(", ")}`
        : "",
    ]
      .filter(Boolean)
      .join(" ; ") || t("add_organizations.none");

  return (
    <Container
      titleNode={
        <>
          <Breadcrumbs
            items={[
              {
                content: (
                  <span className="c__breadcrumbs__button">
                    <Icon name="library_add" />
                    {t("add_organizations.title")}
                  </span>
                ),
              },
            ]}
          />
          <div className="dc__container__content__subtitle">
            {t("add_organizations.subtitle")}
          </div>
        </>
      }
    >
      {step === "input" && (
        <div className="dc__add-organizations">
          {/* Read only on purpose: the scope is the operator's configuration,
              not something to change from here. */}
          <div className="dc__add-organizations__scope">
            {isInfoLoading ? (
              <Spinner />
            ) : isInfoError ? (
              // Not an empty scope: it could not be read.
              <Alert type={VariantType.ERROR}>
                {t("add_organizations.scope_error")}
              </Alert>
            ) : departements.length === 0 && epcis.length === 0 ? (
              <div>{t("add_organizations.no_scope")}</div>
            ) : (
              <>
                {departements.length > 0 && (
                  <div>
                    <div className="dc__add-organizations__label">
                      {t("add_organizations.departements")}
                    </div>
                    <div className="dc__add-organizations__badges">
                      {departements.map((code) => (
                        <Badge key={code} type="neutral">
                          {code}
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}
                {epcis.length > 0 && (
                  <div>
                    <div className="dc__add-organizations__label">
                      {t("add_organizations.epcis")}
                    </div>
                    <div className="dc__add-organizations__badges">
                      {epcis.map((epci) => (
                        <Badge key={epci.siren} type="neutral">
                          {epci.name ? `${epci.name} (${epci.siren})` : epci.siren}
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>

          <TextArea
            label={t("add_organizations.codes")}
            labelDescription={t("add_organizations.codes_help")}
            // The help text is only shown by the classic variant.
            variant="classic"
            rows={14}
            fullWidth
            value={codes}
            onChange={(event) => setCodes(event.target.value)}
          />

          <div className="dc__add-organizations__actions">
            <Button
              color="brand"
              disabled={!codes.trim() || previewMutation.isPending}
              onClick={onPreview}
            >
              {previewMutation.isPending
                ? t("add_organizations.checking")
                : t("add_organizations.check")}
            </Button>
          </div>
        </div>
      )}

      {step === "confirm" && preview && (
        <div className="dc__add-organizations">
          <div className="dc__add-organizations__summary">
            {STATUS_ORDER.filter(
              (status) => entriesByStatus[status].length > 0
            ).map((status) => (
              <Badge key={status} type={BADGE_TYPES[status]}>
                {t(`add_organizations.summary.${status}`, {
                  count: entriesByStatus[status].length,
                })}
              </Badge>
            ))}
          </div>

          {outsideCount > 0 && canBypass && (
            <Alert type={VariantType.WARNING}>
              <div>
                {t("add_organizations.outside_warning", {
                  count: outsideCount,
                  scope: scopeText(preview),
                })}
              </div>
              <Checkbox
                label={t("add_organizations.outside_confirm", {
                  count: outsideCount,
                })}
                checked={allowOutside}
                onChange={(event) => setAllowOutside(event.target.checked)}
              />
            </Alert>
          )}

          {outsideCount > 0 && !canBypass && (
            <Alert type={VariantType.ERROR}>
              {t("add_organizations.outside_refused", {
                count: outsideCount,
                scope: scopeText(preview),
              })}
            </Alert>
          )}

          <table className="dc__add-organizations__table">
            <thead>
              <tr>
                <th>{t("add_organizations.table.status")}</th>
                <th>{t("add_organizations.table.code")}</th>
                <th>{t("add_organizations.table.name")}</th>
                <th>{t("add_organizations.table.type")}</th>
                <th>{t("add_organizations.table.departement")}</th>
              </tr>
            </thead>
            <tbody>
              {STATUS_ORDER.flatMap((status) => entriesByStatus[status]).map(
                (entry, index) => (
                  <tr key={`${entry.code}-${entry.organization?.id ?? index}`}>
                    <td>
                      <Badge type={BADGE_TYPES[entry.status]}>
                        {t(`add_organizations.status.${entry.status}`)}
                      </Badge>
                    </td>
                    <td>{entry.code}</td>
                    <td>{entry.organization?.name ?? ""}</td>
                    <td>
                      {entry.organization
                        ? t(`add_organizations.types.${entry.organization.type}`, {
                            defaultValue: entry.organization.type,
                          })
                        : ""}
                    </td>
                    <td>{entry.organization?.departement_code_insee ?? ""}</td>
                  </tr>
                )
              )}
            </tbody>
          </table>

          <div className="dc__add-organizations__actions">
            <Button
              color="neutral"
              variant="secondary"
              disabled={addMutation.isPending}
              onClick={() => setStep("input")}
            >
              {t("add_organizations.edit")}
            </Button>
            <Button
              color="brand"
              disabled={toAdd.length === 0 || addMutation.isPending}
              onClick={onConfirm}
            >
              {addMutation.isPending
                ? t("add_organizations.adding")
                : t("add_organizations.confirm", { count: toAdd.length })}
            </Button>
          </div>
        </div>
      )}

      {step === "done" && result && (
        <div className="dc__add-organizations">
          <Alert type={VariantType.SUCCESS}>
            {[
              t("add_organizations.done_created", { count: result.created }),
              result.already_existing > 0
                ? t("add_organizations.done_existing", {
                    count: result.already_existing,
                  })
                : "",
            ]
              .filter(Boolean)
              .join(", ")}
          </Alert>
          <div className="dc__add-organizations__actions">
            <Button color="neutral" variant="secondary" onClick={onRestart}>
              {t("add_organizations.add_more")}
            </Button>
            <Button
              color="brand"
              onClick={() =>
                void navigate({
                  to: "/operators/$operator_id",
                  params: { operator_id: operatorId },
                })
              }
            >
              {t("add_organizations.see_list")}
            </Button>
          </div>
        </div>
      )}
    </Container>
  );
}

export const Route = createFileRoute("/operators/$operator_id/add-organizations")({
  component: AddOrganizationsPage,
});
