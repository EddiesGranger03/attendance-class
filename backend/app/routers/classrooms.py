from datetime import date
from typing import List, Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import case, func

from app.core.database import get_db
from app.deps import get_current_user
from app.models.user import User
from app.models.classroom import Classroom
from app.models.student import Student
from app.models.session import AttendanceSession, AttendanceRecord, RevenuePeriod
from app.schemas.classroom import ClassroomCreate, ClassroomUpdate, ClassroomResponse, ClassroomDetailResponse

router = APIRouter(prefix="/classes", tags=["Quản lý Lớp học"])


def _classroom_stats(db: Session, classroom_ids: List[str]) -> dict:
    """Thống kê cho nhiều lớp bằng 2 truy vấn GROUP BY (thay vì 4 truy vấn cho MỖI lớp -> N+1).

    Trả về {classroom_id: (student_count, session_count, unsettled_count, active_revenue, total_revenue)}.
    """
    stats = {cid: (0, 0, 0, 0.0, 0.0) for cid in classroom_ids}
    if not classroom_ids:
        return stats

    student_counts = dict(
        db.query(Student.classroom_id, func.count(Student.id))
        .filter(Student.classroom_id.in_(classroom_ids))
        .group_by(Student.classroom_id)
        .all()
    )
    unsettled = case((AttendanceSession.is_settled == False, 1), else_=0)  # noqa: E712
    unsettled_amount = case((AttendanceSession.is_settled == False, AttendanceSession.total_amount), else_=0.0)  # noqa: E712
    rows = (
        db.query(
            AttendanceSession.classroom_id,
            func.count(AttendanceSession.id),
            func.coalesce(func.sum(unsettled), 0),
            func.coalesce(func.sum(unsettled_amount), 0.0),
            func.coalesce(func.sum(AttendanceSession.total_amount), 0.0),
        )
        .filter(AttendanceSession.classroom_id.in_(classroom_ids))
        .group_by(AttendanceSession.classroom_id)
        .all()
    )
    for cid, session_count, unsettled_count, active_revenue, total_revenue in rows:
        stats[cid] = (student_counts.get(cid, 0), int(session_count), int(unsettled_count),
                      float(active_revenue), float(total_revenue))
    for cid, n in student_counts.items():
        if cid in stats and stats[cid][0] == 0:
            stats[cid] = (n,) + stats[cid][1:]
    return stats


def _build_classroom_response(c: Classroom, stats: tuple, is_settlement_time: bool) -> ClassroomResponse:
    """Dựng ClassroomResponse từ số liệu đã tính sẵn (xem _classroom_stats).

    Dùng chung cho GET /classes và PUT /classes/{id} để hai endpoint trả về cùng dữ liệu.
    """
    student_count, session_count, unsettled_count, active_revenue, total_revenue = stats
    return ClassroomResponse(
        id=c.id,
        teacher_id=c.teacher_id,
        name=c.name,
        student_count=student_count,
        session_count=session_count,
        active_revenue=active_revenue,
        total_revenue=total_revenue,
        needs_settlement=bool(is_settlement_time and unsettled_count > 0),
        created_at=c.created_at
    )


@router.get("", response_model=List[ClassroomResponse])
def get_classrooms(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Any:
    """Lấy toàn bộ danh sách lớp học của giáo viên hiện tại kèm doanh thu kỳ hiện tại & tổng doanh thu."""
    classrooms = db.query(Classroom).filter(Classroom.teacher_id == current_user.id).order_by(Classroom.created_at.desc()).all()
    today = date.today()
    is_settlement_time = today.day >= 2

    stats = _classroom_stats(db, [c.id for c in classrooms])
    return [_build_classroom_response(c, stats[c.id], is_settlement_time) for c in classrooms]


@router.post("", response_model=ClassroomResponse, status_code=status.HTTP_201_CREATED)
def create_classroom(
    classroom_in: ClassroomCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Any:
    """Tạo lớp học mới cho giáo viên."""
    new_classroom = Classroom(
        teacher_id=current_user.id,
        name=classroom_in.name.strip()
    )
    db.add(new_classroom)
    db.commit()
    db.refresh(new_classroom)
    
    return ClassroomResponse(
        id=new_classroom.id,
        teacher_id=new_classroom.teacher_id,
        name=new_classroom.name,
        student_count=0,
        session_count=0,
        active_revenue=0.0,
        total_revenue=0.0,
        needs_settlement=False,
        created_at=new_classroom.created_at
    )


@router.get("/{class_id}", response_model=ClassroomDetailResponse)
def get_classroom_detail(
    class_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Any:
    """Lấy chi tiết lớp học kèm các thống kê (doanh thu kỳ hiện tại, tổng doanh thu, kỳ đã chốt)."""
    classroom = db.query(Classroom).filter(
        Classroom.id == class_id,
        Classroom.teacher_id == current_user.id
    ).first()
    
    if not classroom:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy lớp học này."
        )

    student_count, session_count, active_session_count, active_revenue, total_revenue = _classroom_stats(
        db, [classroom.id]
    )[classroom.id]

    settled_period_count = db.query(func.count(RevenuePeriod.id)).filter(RevenuePeriod.classroom_id == classroom.id).scalar() or 0

    # Số lượt có mặt đếm bằng SQL thay vì nạp toàn bộ records vào bộ nhớ
    total_present = db.query(func.count(AttendanceRecord.id)).join(
        AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id
    ).filter(
        AttendanceSession.classroom_id == classroom.id,
        AttendanceRecord.is_present == True  # noqa: E712
    ).scalar() or 0
    avg_attendance = round(total_present / session_count, 1) if session_count > 0 else 0.0

    today = date.today()
    is_settlement_time = today.day >= 2
    needs_settlement = bool(is_settlement_time and active_session_count > 0)
    reminder = "Đã đến kỳ chốt doanh thu tháng (ngày mùng 2)! Vui lòng Xuất PDF báo cáo & Chốt kỳ doanh thu." if needs_settlement else None

    return ClassroomDetailResponse(
        id=classroom.id,
        teacher_id=classroom.teacher_id,
        name=classroom.name,
        student_count=student_count,
        session_count=session_count,
        active_session_count=active_session_count,
        settled_period_count=settled_period_count,
        active_revenue=float(active_revenue),
        total_revenue=float(total_revenue),
        needs_settlement=needs_settlement,
        settlement_reminder=reminder,
        average_attendance=avg_attendance,
        created_at=classroom.created_at
    )


@router.put("/{class_id}", response_model=ClassroomResponse)
def update_classroom(
    class_id: str,
    classroom_in: ClassroomUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Any:
    """Cập nhật tên lớp học."""
    classroom = db.query(Classroom).filter(
        Classroom.id == class_id,
        Classroom.teacher_id == current_user.id
    ).first()
    
    if not classroom:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy lớp học này."
        )

    if classroom_in.name:
        classroom.name = classroom_in.name.strip()
        db.commit()
        db.refresh(classroom)

    # Trả về đầy đủ doanh thu & cờ chốt kỳ giống GET /classes (tránh FE nhận 0/False sau khi đổi tên)
    is_settlement_time = date.today().day >= 2
    return _build_classroom_response(classroom, _classroom_stats(db, [classroom.id])[classroom.id], is_settlement_time)


@router.delete("/{class_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_classroom(
    class_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Xóa lớp học (toàn bộ học sinh và lịch sử điểm danh sẽ bị xóa tự động)."""
    classroom = db.query(Classroom).filter(
        Classroom.id == class_id,
        Classroom.teacher_id == current_user.id
    ).first()
    
    if not classroom:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy lớp học này."
        )

    db.delete(classroom)
    db.commit()
    return None
