import os
import re
import sys
import json
import time
import requests
from urllib.parse import urljoin, urlparse

# --- CONFIGURATION ---
BASE_URL = "https://taiga.progfeel.co.in"
PROJECT_SLUG = "shivaji-pundit-junction-iii"
AUTH_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0b2tlbl90eXBlIjoiYWNjZXNzIiwiZXhwIjoxNzc5MzYxNzI4LCJqdGkiOiJmOWU3MDc3MTNkNjk0ZDM1OTdmYzJiYWIwY2FkYmJhZiIsInVzZXJfaWQiOjc1MX0.nKNcK_BPLbeR0FCf-xJnDIwSuQrWaTgTGfU4fmotaWs"

BACKUP_DIR = f"taiga_backup_{PROJECT_SLUG}"
RAW_DIR = os.path.join(BACKUP_DIR, "raw_data")
ATTACHMENTS_DIR = os.path.join(BACKUP_DIR, "attachments")

# Create directories
os.makedirs(RAW_DIR, exist_ok=True)
os.makedirs(ATTACHMENTS_DIR, exist_ok=True)

headers = {
    "Authorization": f"Bearer {AUTH_TOKEN}",
    "Content-Type": "application/json",
    "User-Agent": "TaigaBackupTool/1.0"
}

def sanitize_filename(name):
    """Sanitize subject/title to be a safe directory or filename."""
    if not name:
        return "unnamed"
    s = re.sub(r'[^\w\s-]', '', name).strip()
    s = re.sub(r'[-\s]+', '_', s)
    return s[:60]

def get_paginated(endpoint, params=None):
    """Fetch all records from a paginated Taiga API endpoint."""
    if params is None:
        params = {}
    params = params.copy()
    params["page_size"] = 100
    page = 1
    all_results = []
    
    while True:
        params["page"] = page
        url = urljoin(BASE_URL, endpoint)
        print(f"  Fetching: {endpoint} (Page {page})...")
        try:
            response = requests.get(url, headers=headers, params=params, timeout=15)
            if response.status_code == 404:
                print(f"    Resource not found: {endpoint}")
                break
            response.raise_for_status()
            data = response.json()
            if not data or (isinstance(data, list) and len(data) == 0):
                break
            if isinstance(data, list):
                all_results.extend(data)
                if len(data) < params["page_size"]:
                    break
            else:
                # Some endpoints return dict if not paginated
                all_results = data
                break
            page += 1
        except Exception as e:
            print(f"    Error fetching page {page}: {e}")
            break
            
    return all_results

def download_file(url, local_path):
    """Download a file with authorization header and save to local_path."""
    if not url:
        return False
    
    # Handle relative URLs just in case
    if not url.startswith("http"):
        url = urljoin(BASE_URL, url)
        
    print(f"    Downloading attachment: {url} -> {local_path}")
    os.makedirs(os.path.dirname(local_path), exist_ok=True)
    
    try:
        # Attempt with auth header first
        res = requests.get(url, headers=headers, stream=True, timeout=30)
        if res.status_code == 401 or res.status_code == 403:
            # Fallback without headers (e.g. if served from S3 directly without auth)
            res = requests.get(url, stream=True, timeout=30)
        
        res.raise_for_status()
        with open(local_path, "wb") as f:
            for chunk in res.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        return True
    except Exception as e:
        print(f"      [ERROR] Failed to download {url}: {e}")
        return False

def get_history(resource_type, resource_id):
    """Retrieve history/comments for a specific resource."""
    url = urljoin(BASE_URL, f"/api/v1/history/{resource_type}/{resource_id}")
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            return res.json()
        return []
    except Exception as e:
        print(f"    Error fetching history for {resource_type} {resource_id}: {e}")
        return []

def main():
    print("========================================")
    print("TAIGA BACKLOG BACKUP & ARCHIVER")
    print("========================================")
    print(f"Instance URL: {BASE_URL}")
    print(f"Project Slug: {PROJECT_SLUG}")
    
    # 1. Fetch Project Details
    print("\n[1] Fetching project configuration...")
    proj_url = urljoin(BASE_URL, f"/api/v1/projects/by_slug?slug={PROJECT_SLUG}")
    try:
        res = requests.get(proj_url, headers=headers, timeout=15)
        res.raise_for_status()
        project = res.json()
    except Exception as e:
        print(f"[FATAL ERROR] Could not retrieve project slug '{PROJECT_SLUG}': {e}")
        print("Please check your Taiga URL, Project Slug, and Auth Token.")
        sys.exit(1)
        
    project_id = project["id"]
    project_name = project["name"]
    print(f"Found Project: {project_name} (ID: {project_id})")
    
    with open(os.path.join(RAW_DIR, "project.json"), "w", encoding="utf-8") as f:
        json.dump(project, f, indent=2, ensure_ascii=False)
        
    # Helper lists mapping statuses
    us_statuses = {s["id"]: s for s in project.get("us_statuses", [])}
    task_statuses = {s["id"]: s for s in project.get("task_statuses", [])}
    issue_statuses = {s["id"]: s for s in project.get("issue_statuses", [])}
    epic_statuses = {s["id"]: s for s in project.get("epic_statuses", [])}
    points_map = {p["id"]: p for p in project.get("points", [])}

    # 2. Fetch Memberships
    print("\n[2] Fetching project memberships...")
    memberships = get_paginated(f"/api/v1/memberships?project={project_id}")
    with open(os.path.join(RAW_DIR, "memberships.json"), "w", encoding="utf-8") as f:
        json.dump(memberships, f, indent=2, ensure_ascii=False)
        
    # 3. Fetch Milestones (Sprints)
    print("\n[3] Fetching sprints (milestones)...")
    milestones = get_paginated(f"/api/v1/milestones?project={project_id}")
    with open(os.path.join(RAW_DIR, "milestones.json"), "w", encoding="utf-8") as f:
        json.dump(milestones, f, indent=2, ensure_ascii=False)
        
    # 4. Fetch User Stories
    print("\n[4] Fetching user stories...")
    userstories = get_paginated(f"/api/v1/userstories?project={project_id}")
    with open(os.path.join(RAW_DIR, "userstories.json"), "w", encoding="utf-8") as f:
        json.dump(userstories, f, indent=2, ensure_ascii=False)
    print(f"Downloaded {len(userstories)} user stories.")

    # 5. Fetch Tasks
    print("\n[5] Fetching tasks...")
    tasks = get_paginated(f"/api/v1/tasks?project={project_id}")
    with open(os.path.join(RAW_DIR, "tasks.json"), "w", encoding="utf-8") as f:
        json.dump(tasks, f, indent=2, ensure_ascii=False)
    print(f"Downloaded {len(tasks)} tasks.")

    # 6. Fetch Issues
    print("\n[6] Fetching issues...")
    issues = get_paginated(f"/api/v1/issues?project={project_id}")
    with open(os.path.join(RAW_DIR, "issues.json"), "w", encoding="utf-8") as f:
        json.dump(issues, f, indent=2, ensure_ascii=False)
    print(f"Downloaded {len(issues)} issues.")

    # 7. Fetch Epics
    print("\n[7] Fetching epics...")
    epics = get_paginated(f"/api/v1/epics?project={project_id}")
    with open(os.path.join(RAW_DIR, "epics.json"), "w", encoding="utf-8") as f:
        json.dump(epics, f, indent=2, ensure_ascii=False)
    print(f"Downloaded {len(epics)} epics.")

    # 8. Fetch Attachments metadata
    print("\n[8] Fetching attachments lists...")
    us_attachments = get_paginated(f"/api/v1/userstories/attachments?project={project_id}")
    task_attachments = get_paginated(f"/api/v1/tasks/attachments?project={project_id}")
    issue_attachments = get_paginated(f"/api/v1/issues/attachments?project={project_id}")
    epic_attachments = get_paginated(f"/api/v1/epics/attachments?project={project_id}")
    
    with open(os.path.join(RAW_DIR, "userstories_attachments.json"), "w", encoding="utf-8") as f:
        json.dump(us_attachments, f, indent=2, ensure_ascii=False)
    with open(os.path.join(RAW_DIR, "tasks_attachments.json"), "w", encoding="utf-8") as f:
        json.dump(task_attachments, f, indent=2, ensure_ascii=False)
    with open(os.path.join(RAW_DIR, "issues_attachments.json"), "w", encoding="utf-8") as f:
        json.dump(issue_attachments, f, indent=2, ensure_ascii=False)
    with open(os.path.join(RAW_DIR, "epics_attachments.json"), "w", encoding="utf-8") as f:
        json.dump(epic_attachments, f, indent=2, ensure_ascii=False)

    # Dictionary map to group attachments by their parent ID
    us_attach_map = {}
    for att in us_attachments:
        us_attach_map.setdefault(att["object_id"], []).append(att)
        
    task_attach_map = {}
    for att in task_attachments:
        task_attach_map.setdefault(att["object_id"], []).append(att)
        
    issue_attach_map = {}
    for att in issue_attachments:
        issue_attach_map.setdefault(att["object_id"], []).append(att)
        
    epic_attach_map = {}
    for att in epic_attachments:
        epic_attach_map.setdefault(att["object_id"], []).append(att)

    # 9. Fetch History (Comments) for User Stories, Tasks, Issues, Epics
    print("\n[9] Fetching comment history and activities...")
    us_history = {}
    for idx, us in enumerate(userstories):
        print(f"  User Story {idx+1}/{len(userstories)}: #{us['ref']} {us['subject'][:30]}...")
        us_history[us["id"]] = get_history("userstory", us["id"])
        time.sleep(0.1)
        
    task_history = {}
    for idx, t in enumerate(tasks):
        if idx % 10 == 0 or idx == len(tasks)-1:
            print(f"  Task {idx+1}/{len(tasks)}...")
        task_history[t["id"]] = get_history("task", t["id"])
        time.sleep(0.05)

    issue_history = {}
    for idx, issue in enumerate(issues):
        if idx % 10 == 0 or idx == len(issues)-1:
            print(f"  Issue {idx+1}/{len(issues)}...")
        issue_history[issue["id"]] = get_history("issue", issue["id"])
        time.sleep(0.05)

    epic_history = {}
    for idx, epic in enumerate(epics):
        print(f"  Epic {idx+1}/{len(epics)}...")
        epic_history[epic["id"]] = get_history("epic", epic["id"])
        time.sleep(0.05)

    with open(os.path.join(RAW_DIR, "userstory_history.json"), "w", encoding="utf-8") as f:
        json.dump(us_history, f, indent=2, ensure_ascii=False)
    with open(os.path.join(RAW_DIR, "task_history.json"), "w", encoding="utf-8") as f:
        json.dump(task_history, f, indent=2, ensure_ascii=False)
    with open(os.path.join(RAW_DIR, "issue_history.json"), "w", encoding="utf-8") as f:
        json.dump(issue_history, f, indent=2, ensure_ascii=False)
    with open(os.path.join(RAW_DIR, "epic_history.json"), "w", encoding="utf-8") as f:
        json.dump(epic_history, f, indent=2, ensure_ascii=False)

    # 10. Download Attachment Files locally and update data paths
    print("\n[10] Downloading and localizing attachment files...")
    
    # Track attachment paths to embed in data.js
    local_attachment_records = {
        "userstory": {},
        "task": {},
        "issue": {},
        "epic": {}
    }

    # Download User Story attachments
    for us in userstories:
        us_id = us["id"]
        atts = us_attach_map.get(us_id, [])
        if not atts:
            continue
        folder_name = f"US_{us['ref']}_{sanitize_filename(us['subject'])}"
        for att in atts:
            file_name = sanitize_filename(os.path.splitext(att["name"])[0]) + os.path.splitext(att["name"])[1]
            local_rel_path = f"attachments/userstories/{folder_name}/{att['id']}_{file_name}"
            local_abs_path = os.path.join(BACKUP_DIR, local_rel_path)
            
            # Download file
            success = download_file(att["url"], local_abs_path)
            if success:
                local_attachment_records["userstory"].setdefault(us_id, []).append({
                    "id": att["id"],
                    "name": att["name"],
                    "local_path": local_rel_path,
                    "size": att.get("size", 0),
                    "created_date": att.get("created_date")
                })
                
    # Download Task attachments
    task_by_id = {t["id"]: t for t in tasks}
    for t_id, atts in task_attach_map.items():
        t = task_by_id.get(t_id)
        if not t:
            continue
        folder_name = f"TASK_{t['ref']}_{sanitize_filename(t['subject'])}"
        for att in atts:
            file_name = sanitize_filename(os.path.splitext(att["name"])[0]) + os.path.splitext(att["name"])[1]
            local_rel_path = f"attachments/tasks/{folder_name}/{att['id']}_{file_name}"
            local_abs_path = os.path.join(BACKUP_DIR, local_rel_path)
            
            success = download_file(att["url"], local_abs_path)
            if success:
                local_attachment_records["task"].setdefault(t_id, []).append({
                    "id": att["id"],
                    "name": att["name"],
                    "local_path": local_rel_path,
                    "size": att.get("size", 0),
                    "created_date": att.get("created_date")
                })
                
    # Download Issue attachments
    issue_by_id = {i["id"]: i for i in issues}
    for i_id, atts in issue_attach_map.items():
        issue = issue_by_id.get(i_id)
        if not issue:
            continue
        folder_name = f"ISSUE_{issue['ref']}_{sanitize_filename(issue['subject'])}"
        for att in atts:
            file_name = sanitize_filename(os.path.splitext(att["name"])[0]) + os.path.splitext(att["name"])[1]
            local_rel_path = f"attachments/issues/{folder_name}/{att['id']}_{file_name}"
            local_abs_path = os.path.join(BACKUP_DIR, local_rel_path)
            
            success = download_file(att["url"], local_abs_path)
            if success:
                local_attachment_records["issue"].setdefault(i_id, []).append({
                    "id": att["id"],
                    "name": att["name"],
                    "local_path": local_rel_path,
                    "size": att.get("size", 0),
                    "created_date": att.get("created_date")
                })

    # Download Epic attachments
    epic_by_id = {e["id"]: e for e in epics}
    for e_id, atts in epic_attach_map.items():
        epic = epic_by_id.get(e_id)
        if not epic:
            continue
        folder_name = f"EPIC_{epic['ref']}_{sanitize_filename(epic['subject'])}"
        for att in atts:
            file_name = sanitize_filename(os.path.splitext(att["name"])[0]) + os.path.splitext(att["name"])[1]
            local_rel_path = f"attachments/epics/{folder_name}/{att['id']}_{file_name}"
            local_abs_path = os.path.join(BACKUP_DIR, local_rel_path)
            
            success = download_file(att["url"], local_abs_path)
            if success:
                local_attachment_records["epic"].setdefault(e_id, []).append({
                    "id": att["id"],
                    "name": att["name"],
                    "local_path": local_rel_path,
                    "size": att.get("size", 0),
                    "created_date": att.get("created_date")
                })

    # 11. Write data.js for CORS-free local dashboard loading
    print("\n[11] Writing consolidated data.js file...")
    from datetime import datetime
    backup_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    compiled_data = {
        "backup_date": backup_time,
        "project": project,
        "memberships": memberships,
        "milestones": milestones,
        "userstories": userstories,
        "tasks": tasks,
        "issues": issues,
        "epics": epics,
        "attachments": local_attachment_records,
        "history": {
            "userstory": us_history,
            "task": task_history,
            "issue": issue_history,
            "epic": epic_history
        }
    }
    
    data_js_path = os.path.join(BACKUP_DIR, "data.js")
    with open(data_js_path, "w", encoding="utf-8") as f:
        f.write("const TAIGA_DATA = ")
        json.dump(compiled_data, f, indent=2, ensure_ascii=False)
        f.write(";\n")
        
    # 12. Generate backlog.md
    print("\n[12] Generating human-readable backlog.md...")
    generate_backlog_md(project, userstories, milestones, tasks, issues, epics, us_statuses, points_map, local_attachment_records)

    # 13. Copy index.html template
    print("\n[13] Copying dashboard template...")
    script_dir = os.path.dirname(os.path.abspath(__file__)) if __file__ else "."
    html_src = os.path.join(script_dir, "dashboard_template.html")
    if os.path.exists(html_src):
        import shutil
        shutil.copy(html_src, os.path.join(BACKUP_DIR, "index.html"))
        print("  Copied dashboard template dashboard_template.html to backup folder.")
      
    print("\n========================================")
    print("BACKUP COMPLETED SUCCESSFULLY!")
    print(f"Output folder: {BACKUP_DIR}")
    print("========================================")

def generate_backlog_md(project, userstories, milestones, tasks, issues, epics, us_statuses, points_map, attachments):
    """Generate a clean, structured backlog.md file."""
    md_path = os.path.join(BACKUP_DIR, "backlog.md")
    
    # Organize user stories by milestone
    stories_by_milestone = {} # milestone_id -> list of stories
    backlog_stories = []      # unassigned stories
    
    for us in userstories:
        m_id = us.get("milestone")
        if m_id:
            stories_by_milestone.setdefault(m_id, []).append(us)
        else:
            backlog_stories.append(us)
            
    # Organize tasks by user story ID
    tasks_by_us = {}
    for t in tasks:
        us_id = t.get("user_story")
        if us_id:
            tasks_by_us.setdefault(us_id, []).append(t)
            
    milestones_by_id = {m["id"]: m for m in milestones}
    
    from datetime import datetime
    backup_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# Project Archive: {project['name']}\n\n")
        f.write(f"**Backup Date:** {backup_time}\n\n")
        if project.get("description"):
            f.write(f"{project['description']}\n\n")
            
        f.write("## Sprints & Milestones\n\n")
        
        # Sprints Section
        for m in sorted(milestones, key=lambda x: x.get("estimated_start") or "", reverse=True):
            status_str = "Closed" if m.get("closed") else "Active"
            f.write(f"### Sprint: {m['name']} ({status_str})\n")
            f.write(f"- **Dates:** {m.get('estimated_start', 'N/A')} to {m.get('estimated_finish', 'N/A')}\n")
            f.write(f"- **Sprint Goal:** {m.get('user_stories_cohesion', 'N/A')}\n\n")
            
            m_stories = stories_by_milestone.get(m["id"], [])
            if not m_stories:
                f.write("*No user stories in this sprint.*\n\n")
            else:
                for us in sorted(m_stories, key=lambda x: x.get("ref", 0)):
                    write_us_md(f, us, us_statuses, points_map, tasks_by_us.get(us["id"], []), attachments["userstory"].get(us["id"], []))
            f.write("---\n\n")
            
        # Backlog Section
        f.write("## Product Backlog (Unassigned User Stories)\n\n")
        if not backlog_stories:
            f.write("*No unassigned user stories.*\n\n")
        else:
            for us in sorted(backlog_stories, key=lambda x: x.get("ref", 0)):
                write_us_md(f, us, us_statuses, points_map, tasks_by_us.get(us["id"], []), attachments["userstory"].get(us["id"], []))
                
        # Epics Section
        if epics:
            f.write("## Epics\n\n")
            for ep in epics:
                status_obj = project.get("epic_statuses", [])
                status_name = next((s["name"] for s in status_obj if s["id"] == ep.get("status")), "N/A")
                f.write(f"### Epic #{ep['ref']}: {ep['subject']}\n")
                f.write(f"- **Status:** {status_name}\n")
                if ep.get("description"):
                    f.write(f"\n**Description:**\n{ep['description']}\n\n")
                ep_atts = attachments["epic"].get(ep["id"], [])
                if ep_atts:
                    f.write("**Attachments:**\n")
                    for att in ep_atts:
                        f.write(f"- [{att['name']}]({att['local_path']})\n")
                    f.write("\n")
                f.write("---\n\n")

        # Issues Section
        if issues:
            f.write("## Issues\n\n")
            for is_ in issues:
                status_obj = project.get("issue_statuses", [])
                status_name = next((s["name"] for s in status_obj if s["id"] == is_.get("status")), "N/A")
                f.write(f"### Issue #{is_['ref']}: {is_['subject']}\n")
                f.write(f"- **Status:** {status_name} | **Severity:** {is_.get('severity_extra_info', {}).get('name', 'N/A')}\n")
                if is_.get("description"):
                    f.write(f"\n**Description:**\n{is_['description']}\n\n")
                is_atts = attachments["issue"].get(is_["id"], [])
                if is_atts:
                    f.write("**Attachments:**\n")
                    for att in is_atts:
                        f.write(f"- [{att['name']}]({att['local_path']})\n")
                    f.write("\n")
                f.write("---\n\n")

def write_us_md(f, us, us_statuses, points_map, us_tasks, us_attachments):
    """Helper to write a user story block to Markdown."""
    status_id = us.get("status")
    status_name = us_statuses[status_id]["name"] if status_id in us_statuses else "N/A"
    
    # Calculate points sum
    pts_sum = 0
    if us.get("points"):
        for role_id, pt_id in us["points"].items():
            pt_val = points_map.get(pt_id, {}).get("value")
            if pt_val is not None:
                pts_sum += pt_val
                
    f.write(f"#### #{us['ref']}: {us['subject']}\n")
    f.write(f"- **Status:** {status_name} | **Points:** {pts_sum}\n")
    
    # Tags
    if us.get("tags"):
        tags_str = ", ".join([f"`{t}`" for t in us["tags"]])
        f.write(f"- **Tags:** {tags_str}\n")
        
    if us.get("description"):
        f.write(f"\n**Description:**\n{us['description']}\n\n")
        
    # Tasks
    if us_tasks:
        f.write("**Tasks:**\n")
        for t in us_tasks:
            status_str = " [x]" if t.get("is_closed") else " [ ]"
            f.write(f"-{status_str} #{t['ref']} {t['subject']}\n")
        f.write("\n")
        
    # Attachments
    if us_attachments:
        f.write("**Attachments:**\n")
        for att in us_attachments:
            f.write(f"- [{att['name']}]({att['local_path']})\n")
        f.write("\n")
        
    f.write("\n")

if __name__ == "__main__":
    main()
