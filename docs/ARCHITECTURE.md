# Architecture Overview

This document explains the Clean Architecture implementation in this Django project.

---

## Table of Contents

- [Introduction](#introduction)
- [Clean Architecture Principles](#clean-architecture-principles)
- [Layer Structure](#layer-structure)
- [Data Flow](#data-flow)
- [Implementation Details](#implementation-details)
- [Design Patterns](#design-patterns)
- [Benefits](#benefits)
- [Examples](#examples)

---

## Introduction

This project implements **Clean Architecture** (also known as Hexagonal Architecture or Ports and Adapters) to achieve:

- **Separation of Concerns**: Business logic is independent of frameworks
- **Testability**: Easy to test without external dependencies
- **Flexibility**: Easy to swap implementations (e.g., different databases)
- **Maintainability**: Clear structure that's easy to understand and modify

---

## Clean Architecture Principles

### Core Principles

1. **Independence from Frameworks**
   - Business logic doesn't depend on Django or DRF
   - Can switch frameworks without changing business rules

2. **Testability**
   - Business logic can be tested without UI, database, or external services
   - Fast unit tests without integration complexity

3. **Independence from UI**
   - Business logic doesn't know about HTTP, REST, or serialization
   - Can add GraphQL or gRPC without changing business logic

4. **Independence from Database**
   - Business logic doesn't know about Django ORM, PostgreSQL, or SQL
   - Can switch databases without changing business rules

5. **Independence from External Services**
   - Business logic doesn't depend on external APIs or services
   - Easy to mock or replace external dependencies

### Dependency Rule

**Dependencies point inward:**
```
Adapter Layer → Domain Layer → Core Entities
Infrastructure → Domain Layer → Core Entities
```

- Domain layer depends on nothing
- Adapter layer depends on domain layer
- Infrastructure depends on domain layer
- **Never** domain depending on adapter or infrastructure

---

## Layer Structure

### Project Organization

```
user/
├── domain/              # Domain Layer (Pure Business Logic)
│   ├── entity/          # Domain entities (business models)
│   │   ├── user_entity.py
│   │   └── auth_user_entity.py
│   ├── ports/           # Repository interfaces (contracts)
│   │   ├── user_port.py
│   │   └── auth_port.py
│   ├── usecase/         # Business logic (use cases)
│   │   ├── user_usecase.py
│   │   └── auth_user_usecase.py
│   └── error/           # Domain exceptions
│       └── errors.py
│
├── adapter/             # Adapter Layer (HTTP/External Interface)
│   ├── views/           # HTTP controllers
│   │   ├── user_viewsets.py
│   │   └── auth_viewsets.py
│   ├── serializers/     # DRF serializers (DTOs)
│   │   ├── user_serializers.py
│   │   └── auth_serializers.py
│   └── urls/            # URL routing
│       ├── urls.py
│       └── auth_urls.py
│
├── db/                  # Infrastructure Layer (Data Access)
│   └── repository/      # Repository implementations
│       ├── user_repo.py
│       ├── auth_repo.py
│       └── token_repo.py
│
├── services/            # External Services
│   └── notifications.py # Email/notification service
│
└── models.py            # Django models (database schema)
```

---

## Data Flow

### Request Flow (HTTP → Domain → Database)

```
1. HTTP Request
   ↓
2. Adapter Layer (View)
   - Parse HTTP request
   - Create domain entity
   - Validate input
   ↓
3. Dependency Injection
   - Wire concrete implementations
   - Inject repositories and services
   ↓
4. Domain Layer (Use Case)
   - Execute business logic
   - Use repository port (interface)
   - Domain validations
   ↓
5. Infrastructure Layer (Repository)
   - Implement repository interface
   - Access Django models
   - Database operations
   ↓
6. Response Flow
   - Repository returns domain entity
   - Use case returns result
   - Adapter converts to HTTP response
```

### Example: User Login Flow

```python
# 1. ADAPTER: HTTP Request → Domain Entity
credentials = LoginCredentials(
    identifier=request.data.get("identifier"), password=request.data.get("password")
)

# 2. DEPENDENCY INJECTION: Wire implementations
auth_usecase = AuthUserUseCase(
    auth_repository=AuthRepo(),  # Concrete implementation
    token_repository=TokenRepo(),
    notification_service=EmailService(),
)

# 3. DOMAIN: Execute business logic
data, access_token, refresh_token = auth_usecase.login(credentials)

# 4. ADAPTER: Domain result → HTTP Response
response = Response(data, status=200)
response.set_cookie("access_token", access_token)
return response
```

---

## Implementation Details

### 1. Domain Layer

#### Domain Entities

Pure Python dataclasses representing business concepts. No Django dependencies.

**[user/domain/entity/user_entity.py](../user/domain/entity/user_entity.py)**

```python
from dataclasses import dataclass
from typing import Optional


@dataclass
class UserEntity:
    """
    Pure domain entity representing a user.
    No framework dependencies, only business logic.
    """

    id: Optional[int]
    username: str
    email: str
    first_name: str
    last_name: str
    is_active: bool
    password: Optional[str] = None

    def __post_init__(self):
        """Domain validation happens here"""
        self._validate_username()
        self._validate_email()
        self._validate_names()

    def _validate_username(self):
        if not self.username or not self.username.strip():
            raise InvalidUsernameException()

    def _validate_email(self):
        if not self.email or "@" not in self.email:
            raise InvalidEmailException()

    def _validate_names(self):
        if self.first_name and not self.first_name.strip():
            raise InvalidUsernameException("First name cannot be only whitespace")
        if self.last_name and not self.last_name.strip():
            raise InvalidUsernameException("Last name cannot be only whitespace")
```

**Key Points:**
- No Django imports
- Business validation in entity
- Immutable after creation
- Clear business rules

#### Repository Ports (Interfaces)

Define contracts for data access. Domain layer depends on these interfaces, not implementations.

**[user/domain/ports/user_port.py](../user/domain/ports/user_port.py)**

```python
from abc import ABC, abstractmethod

from user.domain.entity.user_entity import UserEntity, UserProfileEntity


class UserRepositoryPort(ABC):
    """
    Repository interface defining data access contracts.
    Domain layer depends on this interface, not Django ORM.
    """

    @abstractmethod
    def find_by_email(self, email: str) -> UserEntity | None:
        """Find a user by email (uniqueness checks)"""
        pass

    @abstractmethod
    def create_user(self, entity: UserEntity) -> UserEntity:
        """Create a new user"""
        pass

    @abstractmethod
    def get_single_user(self, user_id: int) -> UserProfileEntity | None:
        """Retrieve one user's profile"""
        pass

    @abstractmethod
    def delete_user(self, user_id: int) -> None:
        """Soft delete a user"""
        pass
```

**Key Points:**
- Abstract base class (`ABC`) with `@abstractmethod` — **never
  `typing.Protocol`**. ABC is enforced at instantiation, so a repository
  missing a method fails loudly at construction instead of at the first call.
  Protocol is structural and does not require the implementation to name the
  port, which lets a port and its repository drift apart unnoticed.
- Method signatures only, with `pass` bodies (the convention across all ports
  here)
- Domain entities as parameters/returns
- No framework dependencies
- The concrete repository **declares the port in its bases**:
  `class UserRepo(UserRepositoryPort):`

> The methods above are a representative excerpt, not the full port — see the
> file itself for the complete contract.

#### Use Cases

Contain business logic. Depend on repository ports, not implementations.

**[user/domain/usecase/user_usecase.py](../user/domain/usecase/user_usecase.py)**

```python
from user.domain.ports.user_port import UserRepositoryPort
from user.domain.entity.user_entity import UserEntity


class UserUseCase:
    """
    Business logic for user operations.
    Depends on repository port (interface), not concrete implementation.
    """

    def __init__(self, user_repo: UserRepositoryPort):
        self.user_repo = user_repo

    def create_user(
        self, username: str, email: str, password: str, first_name: str, last_name: str
    ) -> UserEntity:
        """
        Business logic for user creation.
        """
        # 1. Create domain entity (triggers validation)
        entity = UserEntity(
            id=None,
            username=username,
            email=email,
            first_name=first_name,
            last_name=last_name,
            is_active=False,  # Business rule: users start inactive
            password=password,
        )

        # 2. Check business rules
        if self.user_repo.username_exists(username):
            raise UserAlreadyExistsException()

        # 3. Delegate persistence to repository
        return self.user_repo.create_user(entity)

    def get_user(self, user_id: int) -> UserEntity:
        """Retrieve user by ID"""
        return self.user_repo.get_user_by_id(user_id)
```

**Key Points:**
- Constructor injection of dependencies
- Business logic only (no HTTP, no SQL)
- Uses repository port (interface)
- Domain entities throughout

---

### 2. Adapter Layer

#### Views (Controllers)

HTTP adapter that converts HTTP requests to domain entities and domain results to HTTP responses.

**[user/adapter/views/auth_viewsets.py](../user/adapter/views/auth_viewsets.py)**

```python
@action(detail=False, methods=["post"])
def cookie_login(self, request):
    """
    Adapter pattern:
    HTTP → Domain → HTTP
    """
    # 1. ADAPTER: Parse HTTP request → Domain entity
    try:
        credentials = LoginCredentials(
            identifier=request.data.get("identifier", ""), password=request.data.get("password", "")
        )
    except ValueError as e:
        return Response({"message": str(e)}, status=400)

    # 2. DEPENDENCY INJECTION: Wire concrete implementations
    auth_usecase = AuthUserUseCase(
        auth_repository=AuthRepo(),
        token_repository=PasswordResetTokenRepo(),
        notification_service=CeleryNotificationService(),
        base_reset_url=settings.RESET_PASSWORD_URL,
        send_emails=not settings.DEBUG,
    )

    # 3. DOMAIN: Execute business logic
    try:
        data, access_token, refresh_token = auth_usecase.login(
            credentials=credentials, use_cookie=True
        )
    except InvalidCredentialsException as e:
        return Response({"message": str(e.message)}, status=401)

    # 4. ADAPTER: Convert result → HTTP response
    response = Response(data, status=200)
    response.set_cookie("access_token", access_token, httponly=True)
    response.set_cookie("refresh_token", refresh_token, httponly=True)
    return response
```

**Key Points:**
- Clear 4-step pattern
- HTTP concerns only in adapter
- Dependency injection at runtime
- Domain exceptions → HTTP status codes

#### Serializers (DTOs)

Data Transfer Objects for HTTP/JSON serialization.

**[user/adapter/serializers/user_serializers.py](../user/adapter/serializers/user_serializers.py)**

```python
class UserRegistrationSerializer(serializers.Serializer):
    """
    HTTP/JSON adapter for user registration.
    Converts JSON → Domain entity
    """

    username = serializers.CharField()
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    first_name = serializers.CharField()
    last_name = serializers.CharField()

    def create(self, validated_data):
        # Convert validated data → Domain entity
        # Call use case
        # Return serialized result
        pass
```

---

### 3. Infrastructure Layer

#### Repository Implementation

Concrete implementation of repository port using Django ORM.

**[user/db/repository/user_repo.py](../user/db/repository/user_repo.py)**

```python
from user.domain.ports.user_port import UserRepositoryPort
from user.domain.entity.user_entity import UserEntity
from user.models import UserProfile, User


class UserRepo(UserRepositoryPort):
    """
    Concrete repository implementation using Django ORM.
    Implements the repository port interface.
    """

    def create_user(self, entity: UserEntity) -> UserEntity:
        """Create user in database"""
        # Django ORM operations here
        django_user = User.objects.create_user(
            username=entity.username,
            email=entity.email,
            password=entity.password,
            first_name=entity.first_name,
            last_name=entity.last_name,
            is_active=entity.is_active,
        )

        # Convert Django model → Domain entity
        return self._to_entity(django_user)

    def get_user_by_id(self, user_id: int) -> UserEntity:
        """Retrieve user from database"""
        try:
            profile = UserProfile.objects.get(user=user_id)
            return self._to_entity(profile.user)
        except UserProfile.DoesNotExist:
            raise UserNotFoundException()

    def _to_entity(self, user: User) -> UserEntity:
        """Convert Django model to domain entity"""
        return UserEntity(
            id=user.pk,
            username=user.username,
            email=user.email,
            first_name=user.first_name or "",
            last_name=user.last_name or "",
            is_active=user.is_active,
            password=None,  # Never expose password
        )
```

**Key Points:**
- Implements repository port interface
- Django ORM hidden behind interface
- Converts between Django models and domain entities
- All database operations isolated here

---

## Design Patterns

### 1. Repository Pattern

**Purpose:** Abstract data access behind an interface

**Benefits:**
- Business logic doesn't know about Django ORM
- Easy to switch databases
- Easy to test with mock repositories
- Clear separation of concerns

**Example:**
```python
# Domain depends on interface
class UserUseCase:
    def __init__(self, user_repo: UserRepositoryPort):
        self.user_repo = user_repo  # Interface, not implementation


# Infrastructure implements interface
class UserRepo(UserRepositoryPort):
    def create_user(self, entity: UserEntity) -> UserEntity:
        # Django ORM operations
        pass
```

### 2. Dependency Injection

**Purpose:** Provide dependencies at runtime, not compile time

**Benefits:**
- Loose coupling
- Easy to test with mocks
- Flexible configuration
- Runtime wiring

**Example:**
```python
# Runtime dependency injection
auth_usecase = AuthUserUseCase(
    auth_repository=AuthRepo(),  # Inject concrete implementation
    token_repository=TokenRepo(),
    notification_service=EmailService(),
)

# Easy to test with mocks
auth_usecase_test = AuthUserUseCase(
    auth_repository=MockAuthRepo(),  # Mock for testing
    token_repository=MockTokenRepo(),
    notification_service=MockEmailService(),
)
```

### 3. Ports and Adapters (Hexagonal Architecture)

**Purpose:** Isolate core business logic from external concerns

**Benefits:**
- Core logic is framework-independent
- Multiple adapters for same domain (REST, GraphQL, CLI)
- Easy to add new interfaces
- Testable without external systems

**Structure:**
```
External World → Adapter → Port (Interface) → Domain Logic
```

**Example:**
```
HTTP Request → View (Adapter) → Repository Port → Use Case
Database → Repository (Adapter) → Repository Port → Use Case
```

### 4. Domain-Driven Design (DDD)

**Purpose:** Model business domain accurately

**Benefits:**
- Ubiquitous language (business terms in code)
- Rich domain models with behavior
- Business rules in domain entities
- Clear boundaries

**Example:**
```python
@dataclass
class UserEntity:
    # Business rules enforced in entity
    def __post_init__(self):
        self._validate_username()
        self._validate_email()
```

---

## Benefits

### 1. Testability

**Easy unit tests:**
```python
def test_create_user():
    # Mock repository
    mock_repo = MockUserRepo()
    usecase = UserUseCase(user_repo=mock_repo)

    # Test business logic without database
    user = usecase.create_user(
        username="test",
        email="test@example.com",
        password="Test@1234",
        first_name="Test",
        last_name="User",
    )

    assert user.username == "test"
    assert user.is_active == False  # Business rule
```

### 2. Maintainability

- **Clear structure:** Each layer has a single responsibility
- **Easy to find code:** Know which layer to look in
- **Easy to modify:** Changes in one layer don't affect others
- **Self-documenting:** Structure reveals architecture

### 3. Flexibility

**Can swap implementations easily:**
```python
# Development: In-memory repository
user_repo = InMemoryUserRepo()

# Production: PostgreSQL repository
user_repo = PostgreSQLUserRepo()

# Testing: Mock repository
user_repo = MockUserRepo()

# Same use case works with all implementations
usecase = UserUseCase(user_repo=user_repo)
```

### 4. Independence

- **Framework independence:** Can switch from Django to FastAPI
- **Database independence:** Can switch from PostgreSQL to MongoDB
- **UI independence:** Can add GraphQL without changing business logic
- **Service independence:** Can change email provider without affecting core

---

## Examples

### Complete Flow: User Registration

**1. Domain Entity ([user/domain/entity/user_entity.py](../user/domain/entity/user_entity.py))**
```python
@dataclass
class UserEntity:
    username: str
    email: str
    password: str
    first_name: str
    last_name: str
```

**2. Repository Port ([user/domain/ports/user_port.py](../user/domain/ports/user_port.py))**
```python
class UserRepositoryPort(ABC):
    @abstractmethod
    def create_user(self, entity: UserEntity) -> UserEntity: ...
```

**3. Use Case ([user/domain/usecase/user_usecase.py](../user/domain/usecase/user_usecase.py))**
```python
class UserUseCase:
    def __init__(self, user_repo: UserRepositoryPort):
        self.user_repo = user_repo

    def register_user(self, username, email, password, first_name, last_name) -> UserEntity:
        # Business logic
        entity = UserEntity(...)
        return self.user_repo.create_user(entity)
```

**4. Repository Implementation ([user/db/repository/user_repo.py](../user/db/repository/user_repo.py))**
```python
class UserRepo(UserRepositoryPort):
    def create_user(self, entity: UserEntity) -> UserEntity:
        # Django ORM operations
        user = User.objects.create_user(...)
        return self._to_entity(user)
```

**5. View Adapter ([user/adapter/views/user_viewsets.py](../user/adapter/views/user_viewsets.py))**
```python
def create(self, request):
    # Parse HTTP → Domain
    usecase = UserUseCase(user_repo=UserRepo())
    user = usecase.register_user(...)

    # Domain → HTTP
    return Response(data, status=201)
```

---

## Best Practices

### 1. Keep Domain Pure

```python
# ✅ Good: Pure domain entity
@dataclass
class UserEntity:
    username: str
    email: str


# ❌ Bad: Domain depending on framework
from django.db import models


class UserEntity(models.Model):  # Don't do this!
    ...
```

### 2. Use Dependency Injection

```python
# ✅ Good: Inject dependencies
def __init__(self, user_repo: UserRepositoryPort):
    self.user_repo = user_repo


# ❌ Bad: Hard-coded dependencies
def __init__(self):
    self.user_repo = UserRepo()  # Tight coupling!
```

### 3. Keep Adapters Thin

```python
# ✅ Good: Adapter only handles HTTP
def create(self, request):
    entity = UserEntity(...)      # HTTP → Domain
    result = usecase.create(...)  # Call use case
    return Response(data)          # Domain → HTTP

# ❌ Bad: Business logic in adapter
def create(self, request):
    # Validation, calculations, business rules...
    # This belongs in use case!
```

### 4. Domain Exceptions

```python
# ✅ Good: Domain exceptions
class UserNotFoundException(DomainException):
    message = "User not found"

# Adapter converts to HTTP status
except UserNotFoundException:
    return Response(status=404)

# ❌ Bad: HTTP exceptions in domain
from rest_framework.exceptions import NotFound
raise NotFound()  # Don't do this in domain!
```

---

## Migration Guide

### Adding a New Feature

**Example: Add "Favorite Users" feature**

1. **Domain Entity** ([user/domain/entity/favorite_entity.py](../user/domain/entity/favorite_entity.py))
   ```python
   @dataclass
   class FavoriteEntity:
       user_id: int
       favorite_user_id: int
   ```

2. **Repository Port** ([user/domain/ports/favorite_port.py](../user/domain/ports/favorite_port.py))
   ```python
   class FavoriteRepositoryPort(ABC):
       @abstractmethod
       def add_favorite(self, entity: FavoriteEntity) -> None: ...
   ```

3. **Use Case** ([user/domain/usecase/favorite_usecase.py](../user/domain/usecase/favorite_usecase.py))
   ```python
   class FavoriteUseCase:
       def add_favorite(self, user_id, favorite_user_id):
           # Business logic
           pass
   ```

4. **Repository** ([user/db/repository/favorite_repo.py](../user/db/repository/favorite_repo.py))
   ```python
   class FavoriteRepo(FavoriteRepositoryPort):
       def add_favorite(self, entity):
           # Django ORM
           pass
   ```

5. **View** ([user/adapter/views/favorite_viewsets.py](../user/adapter/views/favorite_viewsets.py))
   ```python
   def add_favorite(self, request):
       # HTTP adapter
       pass
   ```

---

## Conclusion

Clean Architecture provides:
- **Clear separation** between business logic and technical details
- **Flexibility** to change implementations without affecting business rules
- **Testability** with easy unit testing
- **Maintainability** with clear structure and responsibilities

The initial setup requires more files and structure, but pays off with a maintainable, testable, and flexible codebase.

---

## Further Reading

- [Clean Architecture by Robert C. Martin](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture.html)
- [Hexagonal Architecture by Alistair Cockburn](https://alistair.cockburn.us/hexagonal-architecture/)
- [Domain-Driven Design by Eric Evans](https://www.domainlanguage.com/ddd/)
- [SOLID Principles](https://en.wikipedia.org/wiki/SOLID)
