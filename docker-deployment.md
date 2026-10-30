Docker Deployment

28 September 2026
13:47

# Clean up existing containers
	• docker compose -f docker-compose.yml down 
	• docker compose config --services
	
# Build new containers
	• docker compose -f docker-compose.yml up -d --build 
	
	
# Check backend Logs
	• docker compose -f docker-compose.yml logs -f db backend
	
	
Build only backend
	• docker compose -f docker-compose.yml build --no-cache backend
	• docker compose -f docker-compose.yml up -d --force-recreate backend
	• docker compose -f docker-compose.yml up -d --build frontend


Build only frontend
	• docker compose -f docker-compose.yml up -d --build frontend
	• docker compose -f docker-compose.yml build --no-cache frontend
	• docker compose -f docker-compose.yml up -d --force-recreate frontend
  


# Post Deployment Script
	• docker compose up -d db            # make sure the database is up first 
  • docker compose up -d backend            # make sure the backend is up

	• docker compose run --rm backend python -m scripts.init_db
	• docker compose -f docker-compose.yml exec backend python -m scripts.init_db --reset
	• docker compose run --rm backend python -m scripts.migrate_employee_comment
	• docker compose run --rm backend python -m scripts.migrate_licensing
	• docker compose -f docker-compose.yml exec backend python -m scripts.migrate_licensing
	• docker compose run --rm backend python -m scripts.set_pricing
	• docker compose -f docker-compose.yml exec backend python -m scripts.migrate_feature_management
	• docker compose -f docker-compose.yml exec backend python -m scripts.migrate_password_reset
	• docker compose -f docker-compose.yml exec backend  python -m scripts.migrate_roles
	• docker compose -f docker-compose.yml exec backend  python -m scripts.migrate_bill_codes
	• docker compose -f docker-compose.yml exec backend python -m scripts.migrate_project_bill_codes
	• docker compose -f docker-compose.yml exec backend python -m scripts.migrate_project_assignments


# Truncate DB
	• powershell -ExecutionPolicy Bypass -File ".\backend\scripts\reset-db.ps1"
	• docker compose -f docker-compose.yml exec backend python -m scripts.init_db --reset

# Assign Superuser Access
  Super user: super@softstudio.in
	• First Create admin user using API and then run this script to convert admin to super user
	• API - /api/v1/auth/register
	
		{
		  "email": "super@softstudio.in",
		  "password": "Password123!",
		  "full_name": "Super User",
		  "role": "admin"
		}
		
	• docker exec -it tsheet-local-backend-1 python -m scripts.migrate_superuser --grant super@softstudio.in
	• docker exec -it tsheet-local-backend-1 python -m scripts.migrate_superuser --grant super@thetamind.com
	


# Revoke Super user
docker compose run --rm backend python -m scripts.migrate_superuser --revoke super@thetamind.com

# Change Role
docker compose -f docker-compose.yml exec backend python -m scripts.change_role sales@softstudio.in employee

# Check file content
docker compose -f docker-compose.yml exec backend python -c "import app.models.licensing as m; print('FILE:', m.__file__); print('---'); print(open(m.__file__).read())"

# Emails
Sales Email (hostinger)
sales@softstudio.in
sales@thetamindlabs.com


# Containers
docker compose up -d db   
docker compose up -d backend
docker compose up -d fronend
