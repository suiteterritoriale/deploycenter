import { Spinner, UserMenu } from "@gouvfr-lasuite/ui-components";
import { useAuth, logout } from "@/features/auth/Auth";
import { useOperatorContext } from "@/features/providers/operator";
import { Link } from "@tanstack/react-router";

export const HeaderIcon = () => {
  const { operator, isOperatorLoading } = useOperatorContext();
  return (
    <div className="drive__header__left">
      <Link to="/" className="drive__header__logo" />
      <Link
        {...(operator
          ? {
              to: "/operators/$operator_id",
              params: { operator_id: operator.id },
            }
          : { to: "/" })}
        className="drive__header__operator"
      >
        {operator?.name}
        {isOperatorLoading && <Spinner />}
      </Link>
    </div>
  );
};

// The library's own profile menu: avatar trigger, identity block, logout, and a
// full-screen variant on mobile. It renders nothing when there is no user.
// Its avatar splits full_name ?? email, so neither may reach it as null: a
// superuser logged in through the Django admin has no email (the session is
// shared, the admin being served on the same domain).
export const HeaderRight = () => {
  const { user } = useAuth();
  return (
    <UserMenu
      user={
        user
          ? { full_name: user.full_name || undefined, email: user.email ?? "" }
          : null
      }
      logout={logout}
    />
  );
};
