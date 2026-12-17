<script>
  import { onMount } from 'svelte';

  const api = import.meta.env.VITE_API_URL || 'http://localhost:8000';

  let token = localStorage.getItem('companyagent_token') || '';
  let username = '';
  let password = '';
  let loginError = '';
  let user = null;
  let projects = [];
  let tenantUsers = [];
  let managingProject = null;
  let projectMembers = [];
  let activeSection = 'projects';
  let loading = false;
  let error = '';

  async function request(path, options = {}) {
    const headers = {
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    };

    const response = await fetch(`${api}${path}`, { ...options, headers });

    if (response.status === 401) {
      logout();
      throw new Error('AUTH');
    }

    if (!response.ok) {
      throw new Error(`${response.status}: ${await response.text()}`);
    }

    return response.json();
  }

  async function login() {
    loginError = '';
    loading = true;

    try {
      const result = await request('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      });

      token = result.access_token;
      user = result.user;
      localStorage.setItem('companyagent_token', token);
      await loadWorkspace();
    } catch (err) {
      loginError = err.message === 'AUTH'
        ? 'Invalid username or password.'
        : 'Could not connect to the API.';
    } finally {
      loading = false;
    }
  }

  async function loadWorkspace() {
    user = await request('/api/me');

    if (user.tenant_id) {
      projects = await request(`/api/tenants/${user.tenant_id}/projects`);
      tenantUsers = await request(`/api/tenants/${user.tenant_id}/users`);
    }
  }

  async function createProject() {
    const name = prompt('Project name:');
    if (!name?.trim() || !user?.tenant_id) return;

    try {
      const project = await request(`/api/tenants/${user.tenant_id}/projects`, {
        method: 'POST',
        body: JSON.stringify({ name: name.trim() }),
      });
      projects = [...projects, project].sort((a, b) => a.name.localeCompare(b.name));
    } catch (err) {
      error = err.message;
    }
  }

  async function deleteProject(projectId) {
    if (!confirm('Delete this project?')) return;

    try {
      await request(`/api/projects/${projectId}`, { method: 'DELETE' });
      projects = projects.filter((project) => project.id !== projectId);
    } catch (err) {
      error = err.message;
    }
  }

  async function adminProject(project) {
    const name = prompt('Project name:', project.name);
    if (!name?.trim()) return;

    try {
      const updated = await request(`/api/projects/${project.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ name: name.trim(), description: project.description }),
      });
      projects = projects.map((item) => item.id === updated.id ? updated : item);
    } catch (err) {
      error = err.message;
    }
  }

  async function createTenantUser() {
    const newUsername = prompt('Username:');
    if (!newUsername?.trim()) return;

    const newPassword = prompt('Password (8+ characters):');
    if (!newPassword || newPassword.length < 8) {
      error = 'Password must be at least 8 characters.';
      return;
    }

    try {
      await request('/management/users', {
        method: 'POST',
        body: JSON.stringify({
          auth_subject: newUsername.trim(),
          password: newPassword,
          display_name: newUsername.trim(),
          tenant_id: user.tenant_id,
          is_tenant_admin: false,
        }),
      });
      tenantUsers = await request(`/api/tenants/${user.tenant_id}/users`);
    } catch (err) {
      error = err.message;
    }
  }

  async function removeTenantUser(tenantUser) {
    if (!confirm(`Remove ${tenantUser.display_name || tenantUser.username} from this tenant?`)) return;

    try {
      await request(`/management/users/${tenantUser.id}`, { method: 'DELETE' });
      tenantUsers = tenantUsers.filter((item) => item.id !== tenantUser.id);
    } catch (err) {
      error = err.message;
    }
  }

  async function editTenantUser(tenantUser) {
    const displayName = prompt('Display name:', tenantUser.display_name || '');
    if (displayName === null) return;

    const email = prompt('Email:', tenantUser.email || '');
    if (email === null) return;

    try {
      await request(`/management/users/${tenantUser.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ display_name: displayName, email }),
      });
      tenantUsers = await request(`/api/tenants/${user.tenant_id}/users`);
    } catch (err) {
      error = err.message;
    }
  }

  async function openMemberAdmin(project) {
    managingProject = project;

    try {
      const [members, users] = await Promise.all([
        request(`/api/projects/${project.id}/members`),
        request(`/api/tenants/${project.tenant_id}/users`),
      ]);
      projectMembers = members;
      tenantUsers = users;
    } catch (err) {
      error = err.message;
    }
  }

  function memberFor(id) {
    return projectMembers.find((member) => String(member.id) === String(id));
  }

  async function changeMemberRole(id, role) {
    try {
      await request(`/api/projects/${managingProject.id}/members/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ user_id: id, role }),
      });
      projectMembers = projectMembers.map((member) =>
        member.id === id ? { ...member, role } : member,
      );
    } catch (err) {
      error = err.message;
    }
  }

  async function setMemberRole(id, role) {
    const member = memberFor(id);

    try {
      if (role === 'none') {
        if (member) {
          await request(`/api/projects/${managingProject.id}/members/${id}`, {
            method: 'DELETE',
          });
        }
      } else if (member) {
        await changeMemberRole(id, role);
        return;
      } else {
        await request(`/api/projects/${managingProject.id}/members`, {
          method: 'POST',
          body: JSON.stringify({ user_id: id, role }),
        });
      }

      projectMembers = await request(`/api/projects/${managingProject.id}/members`);
    } catch (err) {
      error = err.message;
    }
  }

  function logout() {
    token = '';
    user = null;
    projects = [];
    tenantUsers = [];
    localStorage.removeItem('companyagent_token');
  }

  onMount(async () => {
    if (token) {
      try {
        await loadWorkspace();
      } catch (_) {
        // The request handler clears invalid sessions.
      }
    }
  });
</script>

<svelte:head>
  <title>CompanyAgent</title>
</svelte:head>

{#if !user}
  <main class="login-page">
    <div class="login-card">
      <div class="brand"><span class="mark">✦</span> CompanyAgent</div>
      <div class="eyebrow">PRIVATE WORKSPACE</div>
      <h1>Welcome back</h1>
      <p>Sign in to continue to your company workspace.</p>

      <form onsubmit={(event) => { event.preventDefault(); login(); }}>
        <label>
          Username
          <input bind:value={username} autocomplete="username" required />
        </label>
        <label>
          Password
          <input type="password" bind:value={password} autocomplete="current-password" required />
        </label>
        {#if loginError}<div class="error">{loginError}</div>{/if}
        <button disabled={loading}>{loading ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </div>
  </main>
{:else}
  <div class="shell">
    <aside class="sidebar">
      <div class="brand"><span class="mark">✦</span><span>CompanyAgent</span></div>
      <div class="tenant-context">
        <div class="eyebrow">TENANT</div>
        <strong>{user?.tenant_name || 'Personal workspace'}</strong>
      </div>

      <nav class="side-nav">
        <button class:active={activeSection === 'projects'} onclick={() => activeSection = 'projects'}>◈ <span>Project Management</span></button>
        {#if user.is_tenant_admin}
          <button class:active={activeSection === 'users'} onclick={() => activeSection = 'users'}>♙ <span>User Management</span></button>
        {/if}
        <button class:active={activeSection === 'skills'} onclick={() => activeSection = 'skills'}>✦ <span>Skill Management</span></button>
        <button class:active={activeSection === 'mcp'} onclick={() => activeSection = 'mcp'}>⌘ <span>MCP Service Registration</span></button>
      </nav>

      <div class="sidebar-footer">
        {user.display_name || username}<br />
        <button class="link" onclick={logout}>Sign out</button>
      </div>
    </aside>

    <main>
      <header>
        <div>
          <div class="eyebrow">WORKSPACE</div>
          <h1>{user?.tenant_name || 'Welcome back'}</h1>
        </div>
        <div class="avatar">{user?.display_name?.[0] || 'U'}</div>
      </header>

      {#if error}<div class="error">{error}</div>{/if}

      {#if activeSection === 'projects'}
        <section class="hero">
          <div>
            <div class="eyebrow">AGENT WORKSPACE</div>
            <h2>What are you working on?</h2>
            <p>Choose a project to view conversations, files, tasks, and agents.</p>
          </div>
          <div class="hero-icon">✦</div>
        </section>

        <section class="section-heading">
          <div><div class="eyebrow">PROJECTS</div><h2>Your projects</h2></div>
          <div class="heading-actions">
            {#if user.is_tenant_admin}<button class="outline" onclick={createTenantUser}>＋ Add user</button>{/if}
            <button class="outline" onclick={createProject}>＋ New project</button>
          </div>
        </section>

        {#if projects.length === 0}
          <div class="empty">No projects in this tenant yet.</div>
        {:else}
          <div class="cards">
            {#each projects as project}
              <article>
                <div class="card-icon">◈</div>
                <h3>{project.name}</h3>
                <p>{project.description || 'A shared workspace for your team and agents.'}</p>
                <span class="status">{project.status}</span>
                {#if project.creator_user_id === user.id}
                  <button class="manage" onclick={() => adminProject(project)}>Admin project</button>
                  <button class="manage" onclick={() => openMemberAdmin(project)}>Project admins & users</button>
                {/if}
                {#if user.is_tenant_admin}<button class="danger" onclick={() => deleteProject(project.id)}>Delete project</button>{/if}
              </article>
            {/each}
          </div>
        {/if}

        {#if managingProject}
          <section class="member-panel">
            <div class="section-heading">
              <div>
                <div class="eyebrow">PROJECT ADMINS & USERS</div>
                <h2>{managingProject.name}</h2>
                <p class="panel-help">Select users and assign their project role. Choose <strong>Administrator</strong> to give project-admin access.</p>
              </div>
              <button class="outline" onclick={() => managingProject = null}>Done</button>
            </div>

            {#each tenantUsers as tenantUser}
              <div class="member-row">
                <span>{tenantUser.display_name || tenantUser.username}</span>
                <select aria-label="Project role" value={memberFor(tenantUser.id)?.role || 'none'} onchange={(event) => setMemberRole(tenantUser.id, event.currentTarget.value)}>
                  {#if memberFor(tenantUser.id)?.role === 'creator'}<option value="creator">Creator</option>{/if}
                  <option value="none">Not a member</option>
                  <option value="administrator">Administrator</option>
                  <option value="contributor">Contributor</option>
                  <option value="watcher">Watcher</option>
                </select>
              </div>
            {/each}
          </section>
        {/if}
      {:else if activeSection === 'users'}
        <section class="management-view">
          <div class="eyebrow">USER MANAGEMENT</div>
          <h2>Tenant users</h2>
          {#if user.is_tenant_admin}<button class="outline" onclick={createTenantUser}>＋ Add user</button>{/if}
          <div class="user-list">
            {#each tenantUsers as tenantUser}
              <div>
                <span>
                  <strong>{tenantUser.display_name || tenantUser.username}</strong>
                  <small>{tenantUser.username}{tenantUser.email ? ` · ${tenantUser.email}` : ''}{tenantUser.is_tenant_admin ? ' · Tenant Admin' : ''}</small>
                </span>
                {#if user.is_tenant_admin}<div class="user-actions"><button class="manage" onclick={() => editTenantUser(tenantUser)}>Edit</button><button class="danger" onclick={() => removeTenantUser(tenantUser)}>Delete</button></div>{/if}
              </div>
            {/each}
          </div>
        </section>
      {:else}
        <section class="management-view">
          <div class="eyebrow">{activeSection === 'skills' ? 'SKILL MANAGEMENT' : 'MCP SERVICE REGISTRATION'}</div>
          <h2>{activeSection === 'skills' ? 'Skills' : 'MCP services'}</h2>
          <p>This management area is ready for configuration.</p>
        </section>
      {/if}
    </main>
  </div>
{/if}
