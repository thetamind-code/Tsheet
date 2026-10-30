// Project Roles (Timesheet Setup). Define the roles people can hold on projects,
// each carrying an Employee or Manager access level - one at a time or by
// bulk import. Admin and Superuser access can't be created here.
import { useEffect, useState } from "react";
import { rolesApi, type RoleOut } from "../lib/api";
import CreateRolePanel from "./CreateRolePanel";

export default function ProjectRolesPage({ isSuperuser = false }: { isSuperuser?: boolean }) {
  const [roles, setRoles] = useState<RoleOut[]>([]);

  function reload() {
    rolesApi
      .list()
      .then(setRoles)
      .catch(() => setRoles([]));
  }

  useEffect(reload, []);

  return (
    <div className="max-w-5xl mx-auto">
      <CreateRolePanel roles={roles} onChanged={reload} isSuperuser={isSuperuser} />
    </div>
  );
}
